use anchor_lang::prelude::*;
use mentat_programs::{cpi, program::MarketFactory, state::MarketAccount};

use crate::{constants::RESOLUTION_SEED, errors::SettlementError, state::ResolutionAccount};

#[derive(Accounts)]
pub struct FinalizeMarket<'info> {
    #[account(mut)]
    pub market: Account<'info, MarketAccount>,
    #[account(
        seeds = [RESOLUTION_SEED, market.key().as_ref()],
        bump,
        has_one = market,
        constraint = !resolution.is_disputed @ SettlementError::MarketUnderDispute,
        constraint = resolution.winning_outcome == market.winning_outcome @ SettlementError::InvalidOutcome,
    )]
    pub resolution: Account<'info, ResolutionAccount>,
    pub market_factory_program: Program<'info, MarketFactory>,
}

pub fn handler(ctx: Context<FinalizeMarket>) -> Result<()> {
    // open_dispute accepts disputes through the deadline, inclusive.
    require!(
        Clock::get()?.unix_timestamp > ctx.accounts.resolution.settlement_deadline,
        SettlementError::SettlementDeadlineNotPassed
    );

    let market = ctx.accounts.market.key();
    let seeds = &[RESOLUTION_SEED, market.as_ref(), &[ctx.bumps.resolution]];
    cpi::settle_market(CpiContext::new_with_signer(
        ctx.accounts.market_factory_program.to_account_info(),
        cpi::accounts::SetResolution {
            market: ctx.accounts.market.to_account_info(),
            resolution: ctx.accounts.resolution.to_account_info(),
        },
        &[seeds],
    ))
}

use anchor_lang::prelude::*;

use crate::constants::*;
use crate::errors::SettlementError;
use crate::events::*;
use crate::state::*;

use mentat_programs::{cpi, program::MarketFactory, state::MarketAccount};

#[derive(Accounts)]
pub struct ResolveMarket<'info> {
    pub resolver: Signer<'info>,

    #[account(mut)]
    pub market: Account<'info, MarketAccount>,

    #[account(
        has_one = market,
        seeds = [PROOF_SEED, market.key().as_ref(), proof.proof_id.to_le_bytes().as_ref()],
        bump = proof.bump,
        constraint = proof.status == ProofStatus::Verified @ SettlementError::ProofNotVerified,
    )]
    pub proof: Account<'info, ProofAccount>,

    /// Resolution account
    #[account(
        mut,
        seeds = [RESOLUTION_SEED, market.key().as_ref()],
        bump,
        has_one = market,
        constraint = !resolution.is_disputed @ SettlementError::MarketUnderDispute,
    )]
    pub resolution: Account<'info, ResolutionAccount>,

    pub market_factory_program: Program<'info, MarketFactory>,
}

pub fn handler(ctx: Context<ResolveMarket>, winning_outcome: u8) -> Result<()> {
    let resolution = &mut ctx.accounts.resolution;

    // Check resolution not already done
    require!(
        resolution.winning_outcome == 255,
        SettlementError::MarketAlreadyResolved
    );

    // Ensure minimum verifications met (at least 1 verified proof)
    require!(
        resolution.verified_proofs >= MIN_VERIFICATIONS as u64,
        SettlementError::MinVerificationsNotMet
    );

    require!(
        ctx.accounts.proof.outcome_index == winning_outcome,
        SettlementError::InvalidOutcome
    );

    if ctx.accounts.market.total_trades > 0 {
        let creator = ctx.accounts.market.creator;
        require!(
            ctx.accounts.resolver.key() != creator && ctx.accounts.proof.verifier != creator,
            SettlementError::CreatorCannotResolve
        );
    }

    let market = ctx.accounts.market.key();
    let seeds = &[RESOLUTION_SEED, market.as_ref(), &[ctx.bumps.resolution]];
    cpi::set_resolution(
        CpiContext::new_with_signer(
            ctx.accounts.market_factory_program.to_account_info(),
            cpi::accounts::SetResolution {
                market: ctx.accounts.market.to_account_info(),
                resolution: resolution.to_account_info(),
            },
            &[seeds],
        ),
        winning_outcome,
    )?;

    // Update resolution
    resolution.resolver = ctx.accounts.resolver.key();
    resolution.winning_outcome = winning_outcome;
    resolution.resolved_at = Clock::get()?.unix_timestamp;

    // Set settlement deadline for disputes
    resolution.settlement_deadline = resolution
        .resolved_at
        .checked_add(MIN_SETTLEMENT_DELAY)
        .ok_or(SettlementError::MathOverflow)?;

    // Calculate total payout from liquidity pool
    // For simplicity, we'll set this during claim_payout
    // In production, this would read from the liquidity pool account
    resolution.total_payout = 0; // Will be calculated during claims

    msg!(
        "Market {} resolved with outcome {}",
        ctx.accounts.market.key(),
        winning_outcome
    );
    msg!("Settlement deadline: {}", resolution.settlement_deadline);
    msg!(
        "Dispute period open until: {}",
        resolution.settlement_deadline
    );

    // Emit resolution event
    emit!(MarketResolved {
        market: ctx.accounts.market.key(),
        resolver: ctx.accounts.resolver.key(),
        winning_outcome,
        total_payout: resolution.total_payout,
        settlement_deadline: resolution.settlement_deadline,
        timestamp: Clock::get()?.unix_timestamp,
    });

    Ok(())
}

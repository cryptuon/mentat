use anchor_lang::prelude::*;

use crate::{errors::MarketError, events::MarketStateChanged, state::*};

// Keep the dependency one-way: settlement imports the factory CPI client.
pub const SETTLEMENT_ID: Pubkey = pubkey!("mktRU9S5U6cKzX6dvKeyUgm8g8VPRZxuzizfNX18cR1");

#[derive(Accounts)]
pub struct SetResolution<'info> {
    #[account(mut)]
    pub market: Account<'info, MarketAccount>,
    #[account(
        seeds = [b"resolution", market.key().as_ref()],
        bump,
        seeds::program = SETTLEMENT_ID,
        owner = SETTLEMENT_ID,
    )]
    pub resolution: Signer<'info>,
}

pub fn handler(ctx: Context<SetResolution>, winning_outcome: u8) -> Result<()> {
    let market = &mut ctx.accounts.market;
    let now = Clock::get()?.unix_timestamp;
    require!(
        matches!(market.state, MarketState::Active | MarketState::Frozen)
            && market.winning_outcome == u8::MAX,
        MarketError::InvalidStateTransition
    );
    require!(
        now >= market.resolution_deadline,
        MarketError::ResolutionDeadlineNotReached
    );
    require!(
        winning_outcome < market.num_outcomes,
        MarketError::InvalidOutcomeIndex
    );

    market.winning_outcome = winning_outcome;
    market.resolved_at = now;
    transition(ctx.accounts, MarketState::Resolved, now)
}

pub fn settle(ctx: Context<SetResolution>) -> Result<()> {
    let market = &ctx.accounts.market;
    require!(
        market.state == MarketState::Resolved && market.winning_outcome < market.num_outcomes,
        MarketError::InvalidStateTransition
    );
    transition(
        ctx.accounts,
        MarketState::Settled,
        Clock::get()?.unix_timestamp,
    )
}

fn transition(accounts: &mut SetResolution, state: MarketState, timestamp: i64) -> Result<()> {
    let market = &mut accounts.market;
    let old_state = std::mem::replace(&mut market.state, state);
    emit!(MarketStateChanged {
        market: market.key(),
        old_state: format!("{:?}", old_state),
        new_state: format!("{:?}", market.state),
        authority: accounts.resolution.key(),
        timestamp,
    });
    Ok(())
}

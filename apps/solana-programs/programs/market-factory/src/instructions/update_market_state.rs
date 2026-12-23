use anchor_lang::prelude::*;

use crate::errors::MarketError;
use crate::events::*;
use crate::state::*;

#[derive(Accounts)]
pub struct UpdateMarketState<'info> {
    /// Market creator
    #[account(mut)]
    pub authority: Signer<'info>,

    /// Market account
    #[account(
        mut,
        constraint = market.creator == authority.key() @ MarketError::Unauthorized,
    )]
    pub market: Account<'info, MarketAccount>,
}

pub fn handler(ctx: Context<UpdateMarketState>, new_state: u8) -> Result<()> {
    let market = &mut ctx.accounts.market;

    // Parse new state
    let new_market_state = match new_state {
        0 => MarketState::Initializing,
        1 => MarketState::Active,
        2 => MarketState::Frozen,
        3 => MarketState::Resolved,
        4 => MarketState::Settled,
        5 => MarketState::Closed,
        6 => MarketState::Disputed,
        _ => return Err(MarketError::InvalidStateTransition.into()),
    };

    require!(
        creator_transition(&market.state, &new_market_state),
        MarketError::InvalidStateTransition
    );

    let old_state = std::mem::replace(&mut market.state, new_market_state);

    emit!(MarketStateChanged {
        market: market.key(),
        old_state: format!("{:?}", old_state),
        new_state: format!("{:?}", market.state),
        authority: ctx.accounts.authority.key(),
        timestamp: Clock::get()?.unix_timestamp,
    });

    msg!(
        "Market state updated from {:?} to {:?}",
        old_state,
        market.state
    );

    Ok(())
}

fn creator_transition(from: &MarketState, to: &MarketState) -> bool {
    use MarketState::*;
    matches!(
        (from, to),
        (Initializing | Frozen, Active) | (Active, Frozen)
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn creator_can_only_activate_freeze_or_resume() {
        use MarketState::*;
        assert!(creator_transition(&Initializing, &Active));
        assert!(creator_transition(&Active, &Frozen));
        assert!(creator_transition(&Frozen, &Active));
        for state in [
            Initializing,
            Active,
            Frozen,
            Resolved,
            Disputed,
            Settled,
            Closed,
        ] {
            for target in [Resolved, Settled, Closed] {
                assert!(!creator_transition(&state, &target));
            }
        }
    }
}

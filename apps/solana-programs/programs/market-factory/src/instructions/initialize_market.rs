use anchor_lang::prelude::*;
use anchor_lang::system_program::{transfer, Transfer};

use crate::constants::*;
use crate::errors::MarketError;
use crate::events::*;
use crate::state::*;

#[derive(Accounts)]
#[instruction(market_id: u64)]
pub struct InitializeMarket<'info> {
    /// Market creator
    #[account(mut)]
    pub creator: Signer<'info>,

    /// Market account PDA
    #[account(
        init,
        payer = creator,
        space = MarketAccount::LEN,
        seeds = [MARKET_SEED, market_id.to_le_bytes().as_ref()],
        bump
    )]
    pub market: Account<'info, MarketAccount>,

    /// Liquidity pool PDA
    #[account(
        init,
        payer = creator,
        space = LiquidityPoolAccount::LEN,
        seeds = [POOL_SEED, market.key().as_ref()],
        bump
    )]
    pub liquidity_pool: Account<'info, LiquidityPoolAccount>,

    #[account(
        init,
        payer = creator,
        space = LPPositionAccount::LEN,
        seeds = [LP_POSITION_SEED, liquidity_pool.key().as_ref(), creator.key().as_ref()],
        bump
    )]
    pub lp_position: Account<'info, LPPositionAccount>,

    /// Fee vault PDA
    #[account(
        init,
        payer = creator,
        space = FeeVaultAccount::LEN,
        seeds = [FEE_VAULT_SEED, market.key().as_ref()],
        bump
    )]
    pub fee_vault: Account<'info, FeeVaultAccount>,

    pub system_program: Program<'info, System>,
}

pub fn handler(
    ctx: Context<InitializeMarket>,
    market_id: u64,
    question_text: String,
    outcomes: Vec<String>,
    trading_fee_bps: u16,
    resolution_deadline: i64,
    initial_liquidity: u64,
) -> Result<()> {
    // Validate inputs
    require!(
        outcomes.len() >= MIN_OUTCOMES as usize && outcomes.len() <= MAX_OUTCOMES as usize,
        MarketError::InvalidNumberOfOutcomes
    );

    require!(
        question_text.len() <= MAX_QUESTION_LENGTH,
        MarketError::QuestionTextTooLong
    );

    require!(
        trading_fee_bps <= MAX_TRADING_FEE_BPS,
        MarketError::TradingFeeTooHigh
    );

    require!(
        initial_liquidity >= MIN_LIQUIDITY,
        MarketError::InsufficientLiquidity
    );

    let current_time = Clock::get()?.unix_timestamp;
    require!(
        resolution_deadline > current_time + MIN_RESOLUTION_DELAY,
        MarketError::ResolutionDeadlinePassed
    );

    // Initialize market account
    let market = &mut ctx.accounts.market;
    market.market_id = market_id;
    market.creator = ctx.accounts.creator.key();
    market.question_text = question_text.clone();
    market.num_outcomes = outcomes.len() as u8;
    market.state = MarketState::Initializing;
    market.trading_fee_bps = trading_fee_bps;
    market.settlement_fee_bps = 100; // 1% default settlement fee
    market.liquidity_pool = ctx.accounts.liquidity_pool.key();
    market.fee_vault = ctx.accounts.fee_vault.key();
    market.resolution_deadline = resolution_deadline;
    market.total_volume = 0;
    market.total_trades = 0;
    market.created_at = current_time;
    market.resolved_at = 0;
    market.winning_outcome = 255; // Not resolved
    market.bump = ctx.bumps.market;

    // Initialize liquidity pool
    let pool = &mut ctx.accounts.liquidity_pool;
    pool.market = market.key();

    pool.reserves = split_deposit(initial_liquidity, outcomes.len())?;

    // The product of the reserves does not fit in a u128 for markets with
    // five or more outcomes, and no instruction reads or updates it, so the
    // field is left at zero. It stays in the account so the layout
    // (`LiquidityPoolAccount::LEN`) and the IDL do not change.
    pool.invariant = 0;

    pool.lp_token_supply = initial_liquidity;
    pool.fee_vault = ctx.accounts.fee_vault.key();
    pool.total_fees_collected = 0;
    pool.bump = ctx.bumps.liquidity_pool;

    ctx.accounts.lp_position.set_inner(LPPositionAccount {
        pool: pool.key(),
        owner: market.creator,
        lp_tokens: pool.lp_token_supply,
        initial_investment: initial_liquidity,
        fees_earned: 0,
        created_at: current_time,
        last_updated: current_time,
        bump: ctx.bumps.lp_position,
    });

    // Initialize fee vault
    let fee_vault = &mut ctx.accounts.fee_vault;
    fee_vault.market = market.key();
    fee_vault.total_collected = 0;
    fee_vault.total_withdrawn = 0;
    fee_vault.bump = ctx.bumps.fee_vault;

    // Transfer initial liquidity from creator to pool
    transfer(
        CpiContext::new(
            ctx.accounts.system_program.to_account_info(),
            Transfer {
                from: ctx.accounts.creator.to_account_info(),
                to: ctx.accounts.liquidity_pool.to_account_info(),
            },
        ),
        initial_liquidity,
    )?;

    // Update market state to Active
    market.state = MarketState::Active;

    // Emit event
    emit!(MarketCreated {
        market_id,
        market: market.key(),
        creator: ctx.accounts.creator.key(),
        question_text,
        num_outcomes: outcomes.len() as u8,
        trading_fee_bps,
        resolution_deadline,
        timestamp: current_time,
    });

    msg!("Market {} created successfully", market_id);
    msg!("Outcomes: {}", outcomes.len());
    msg!("Initial liquidity: {} lamports", initial_liquidity);

    Ok(())
}

/// Credit the first outcome with any lamports left after the even split.
pub(super) fn split_deposit(amount: u64, num_outcomes: usize) -> Result<Vec<u64>> {
    let count = num_outcomes as u64;
    let share = amount
        .checked_div(count)
        .ok_or(MarketError::DivisionByZero)?;
    let mut reserves = vec![share; num_outcomes];
    reserves[0] = share
        .checked_add(amount % count)
        .ok_or(MarketError::MathOverflow)?;
    Ok(reserves)
}

#[cfg(test)]
mod tests {
    use super::*;

    const LAMPORTS_PER_SOL: u64 = 1_000_000_000;

    #[test]
    fn initial_reserves_two_outcomes_split_evenly() {
        assert_eq!(split_deposit(MIN_LIQUIDITY, 2).unwrap(), vec![500_000; 2]);
    }

    #[test]
    fn initial_reserves_five_outcomes_with_ten_sol() {
        // Overflowed the old u128 product (about 0.25 SOL was the limit).
        let reserves = split_deposit(10 * LAMPORTS_PER_SOL, 5).unwrap();
        assert_eq!(reserves, vec![2 * LAMPORTS_PER_SOL; 5]);
    }

    #[test]
    fn initial_reserves_ten_outcomes_with_min_liquidity() {
        // Overflowed the old u128 product even at MIN_LIQUIDITY.
        let reserves = split_deposit(MIN_LIQUIDITY, MAX_OUTCOMES as usize).unwrap();
        assert_eq!(reserves, vec![100_000; 10]);
    }

    #[test]
    fn initial_reserves_credits_remainder_to_first_outcome() {
        let reserves = split_deposit(1_000_003, 5).unwrap();
        assert_eq!(reserves, vec![200_003, 200_000, 200_000, 200_000, 200_000]);
        assert_eq!(reserves.iter().sum::<u64>(), 1_000_003);
    }

    #[test]
    fn initial_reserves_handles_max_liquidity() {
        let reserves = split_deposit(u64::MAX, MAX_OUTCOMES as usize).unwrap();
        assert_eq!(reserves.len(), 10);
        assert_eq!(reserves.iter().sum::<u64>(), u64::MAX);
        assert!(reserves[1..].iter().all(|&r| r == u64::MAX / 10));
    }
}

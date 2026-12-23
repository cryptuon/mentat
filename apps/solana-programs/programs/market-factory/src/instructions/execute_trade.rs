use anchor_lang::prelude::*;
use anchor_lang::system_program::{transfer, Transfer};

use crate::constants::*;
use crate::errors::MarketError;
use crate::events::*;
use crate::state::*;

#[derive(Accounts)]
pub struct ExecuteTrade<'info> {
    /// Trader
    #[account(mut)]
    pub trader: Signer<'info>,

    /// Market account
    #[account(
        mut,
        constraint = market.state == MarketState::Active @ MarketError::MarketNotActive,
    )]
    pub market: Account<'info, MarketAccount>,

    /// Liquidity pool
    #[account(
        mut,
        seeds = [POOL_SEED, market.key().as_ref()],
        bump = liquidity_pool.bump,
        constraint = liquidity_pool.market == market.key(),
    )]
    pub liquidity_pool: Account<'info, LiquidityPoolAccount>,

    /// Fee vault
    #[account(
        mut,
        seeds = [FEE_VAULT_SEED, market.key().as_ref()],
        bump = fee_vault.bump,
        constraint = fee_vault.market == market.key(),
    )]
    pub fee_vault: Account<'info, FeeVaultAccount>,

    /// Trader's position account
    #[account(
        init_if_needed,
        payer = trader,
        space = PositionAccount::LEN,
        seeds = [POSITION_SEED, market.key().as_ref(), trader.key().as_ref()],
        bump,
    )]
    pub position: Account<'info, PositionAccount>,

    pub system_program: Program<'info, System>,
}

pub fn handler(
    ctx: Context<ExecuteTrade>,
    outcome_index: u8,
    amount: u64,
    is_buy: bool,
    min_out: u64,
) -> Result<()> {
    // Validate inputs
    require!(amount > 0, MarketError::InvalidAmount);
    require!(
        outcome_index < ctx.accounts.market.num_outcomes,
        MarketError::InvalidOutcomeIndex
    );
    require!(
        trading_open(
            Clock::get()?.unix_timestamp,
            ctx.accounts.market.resolution_deadline
        ),
        MarketError::ResolutionDeadlinePassed
    );

    let market = &mut ctx.accounts.market;
    let pool = &mut ctx.accounts.liquidity_pool;
    let fee_vault = &mut ctx.accounts.fee_vault;
    let position = &mut ctx.accounts.position;

    // Initialize position if new
    if position.owner == Pubkey::default() {
        position.market = market.key();
        position.owner = ctx.accounts.trader.key();
        position.shares = vec![0; market.num_outcomes as usize];
        position.total_invested = 0;
        position.realized_pnl = 0;
        position.last_updated = Clock::get()?.unix_timestamp;
        position.bump = ctx.bumps.position;
    }

    let reserve = pool.reserves[outcome_index as usize];
    let (shares, price, fee) = if is_buy {
        let (amount_after_fee, fee) = deduct_fee(amount, market.trading_fee_bps)?;
        let shares = calculate_shares_for_buy(reserve, amount_after_fee, min_out)?;
        let expected_price = calculate_price(amount_after_fee, shares);

        // Update pool reserves (add lamports, decrease outcome tokens)
        pool.reserves[outcome_index as usize] = pool.reserves[outcome_index as usize]
            .checked_add(amount_after_fee)
            .ok_or(MarketError::MathOverflow)?;

        // Update position
        position.shares[outcome_index as usize] = position.shares[outcome_index as usize]
            .checked_add(shares)
            .ok_or(MarketError::MathOverflow)?;
        position.total_invested = position
            .total_invested
            .checked_add(amount)
            .ok_or(MarketError::MathOverflow)?;

        // Transfer lamports from trader to pool
        transfer(
            CpiContext::new(
                ctx.accounts.system_program.to_account_info(),
                Transfer {
                    from: ctx.accounts.trader.to_account_info(),
                    to: pool.to_account_info(),
                },
            ),
            amount_after_fee,
        )?;

        (shares, expected_price, fee)
    } else {
        // SELL: Check if trader has enough shares
        require!(
            position.shares[outcome_index as usize] >= amount,
            MarketError::InsufficientShares
        );

        let (lamports, fee) =
            calculate_lamports_for_sell(reserve, amount, market.trading_fee_bps, min_out)?;
        let gross = lamports.checked_add(fee).ok_or(MarketError::MathOverflow)?;
        let expected_price = calculate_price(gross, amount);

        // Update pool reserves (remove lamports, increase outcome tokens)
        pool.reserves[outcome_index as usize] = pool.reserves[outcome_index as usize]
            .checked_sub(gross)
            .ok_or(MarketError::InsufficientLiquidity)?;

        // Realized P&L: cost basis of the sold shares is computed against the
        // position size *before* the sale, so selling an entire position does
        // not divide by zero.
        let total_shares_before: u64 = position.shares.iter().sum();
        let cost_basis = cost_basis_for_sale(position.total_invested, amount, total_shares_before)?;
        let pnl = (lamports as i64)
            .checked_sub(cost_basis as i64)
            .ok_or(MarketError::MathOverflow)?;
        position.realized_pnl = position
            .realized_pnl
            .checked_add(pnl)
            .ok_or(MarketError::MathOverflow)?;
        position.total_invested = position
            .total_invested
            .checked_sub(cost_basis)
            .ok_or(MarketError::MathOverflow)?;

        // Update position
        position.shares[outcome_index as usize] = position.shares[outcome_index as usize]
            .checked_sub(amount)
            .ok_or(MarketError::MathOverflow)?;

        // Split the gross payout between the seller and the fee vault.
        pool.sub_lamports(gross)?;
        ctx.accounts.trader.add_lamports(lamports)?;
        fee_vault.add_lamports(fee)?;

        (amount, expected_price, fee)
    };

    if is_buy && fee > 0 {
        transfer(
            CpiContext::new(
                ctx.accounts.system_program.to_account_info(),
                Transfer {
                    from: ctx.accounts.trader.to_account_info(),
                    to: fee_vault.to_account_info(),
                },
            ),
            fee,
        )?;
    }

    if fee > 0 {
        fee_vault.total_collected = fee_vault
            .total_collected
            .checked_add(fee)
            .ok_or(MarketError::MathOverflow)?;
        pool.total_fees_collected = pool
            .total_fees_collected
            .checked_add(fee)
            .ok_or(MarketError::MathOverflow)?;
    }

    // Update market stats
    market.total_volume = market
        .total_volume
        .checked_add(amount)
        .ok_or(MarketError::MathOverflow)?;
    market.total_trades = market
        .total_trades
        .checked_add(1)
        .ok_or(MarketError::MathOverflow)?;

    position.last_updated = Clock::get()?.unix_timestamp;

    // Emit event
    emit!(TradeExecuted {
        market: market.key(),
        trader: ctx.accounts.trader.key(),
        outcome_index,
        is_buy,
        amount,
        price,
        fee,
        shares,
        timestamp: Clock::get()?.unix_timestamp,
    });

    msg!(
        "Trade executed: {} {} shares of outcome {} at price {}",
        if is_buy { "Bought" } else { "Sold" },
        shares,
        outcome_index,
        price
    );

    Ok(())
}

/// Trading and new liquidity are allowed only strictly before the market's
/// resolution deadline. At the deadline the outcome may already be public, and
/// `update_market_state` lets the market move to resolution from that moment
/// (`now >= resolution_deadline`), so the two checks meet at the same instant.
pub(crate) fn trading_open(now: i64, resolution_deadline: i64) -> bool {
    now < resolution_deadline
}

/// Calculate shares received when buying
fn calculate_shares_for_buy(reserve: u64, amount: u64, min_out: u64) -> Result<u64> {
    // Simplified calculation for better precision
    let new_reserve = reserve
        .checked_add(amount)
        .ok_or(MarketError::MathOverflow)?;

    // Calculate shares based on price impact
    let shares = (amount as u128)
        .checked_mul(reserve as u128)
        .ok_or(MarketError::MathOverflow)?
        .checked_div(new_reserve as u128)
        .ok_or(MarketError::DivisionByZero)? as u64;

    require!(shares >= min_out, MarketError::SlippageExceeded);
    Ok(shares)
}

/// Calculate lamports received when selling
fn calculate_lamports_for_sell(
    reserve: u64,
    shares: u64,
    fee_bps: u16,
    min_out: u64,
) -> Result<(u64, u64)> {
    // Ensure we have enough liquidity
    require!(reserve > shares, MarketError::InsufficientLiquidity);

    let lamports = (shares as u128)
        .checked_mul(reserve as u128)
        .ok_or(MarketError::MathOverflow)?
        .checked_div(
            (reserve as u128)
                .checked_add(shares as u128)
                .ok_or(MarketError::MathOverflow)?,
        )
        .ok_or(MarketError::DivisionByZero)? as u64;

    let (net, fee) = deduct_fee(lamports, fee_bps)?;
    require!(net >= min_out, MarketError::SlippageExceeded);
    Ok((net, fee))
}

/// Pro-rata cost basis of `shares_sold` out of a position holding
/// `total_shares` (summed across outcomes) with `total_invested` lamports.
fn cost_basis_for_sale(total_invested: u64, shares_sold: u64, total_shares: u64) -> Result<u64> {
    require!(total_shares > 0, MarketError::InsufficientShares);
    let basis = (total_invested as u128)
        .checked_mul(shares_sold as u128)
        .ok_or(MarketError::MathOverflow)?
        .checked_div(total_shares as u128)
        .ok_or(MarketError::DivisionByZero)?;
    u64::try_from(basis).map_err(|_| error!(MarketError::MathOverflow))
}

/// Calculate price with precision
fn calculate_price(lamports: u64, shares: u64) -> u64 {
    if shares == 0 {
        return 0;
    }
    (lamports as u128)
        .checked_mul(PRICE_PRECISION as u128)
        .unwrap_or(0)
        .checked_div(shares as u128)
        .unwrap_or(0) as u64
}

/// Return net lamports and the fee, rounded down to whole lamports.
fn deduct_fee(lamports: u64, fee_bps: u16) -> Result<(u64, u64)> {
    let fee = (lamports as u128)
        .checked_mul(fee_bps as u128)
        .ok_or(MarketError::MathOverflow)?
        .checked_div(BPS_DENOMINATOR as u128)
        .ok_or(MarketError::DivisionByZero)?;
    let fee = u64::try_from(fee).map_err(|_| error!(MarketError::MathOverflow))?;
    let net = lamports.checked_sub(fee).ok_or(MarketError::MathOverflow)?;
    Ok((net, fee))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn buy_enforces_minimum_shares() {
        assert_eq!(calculate_shares_for_buy(900, 100, 90).unwrap(), 90);
        assert_eq!(
            calculate_shares_for_buy(900, 100, 91).unwrap_err(),
            error!(MarketError::SlippageExceeded)
        );
    }

    #[test]
    fn sell_enforces_minimum_after_lamport_fee() {
        // 1,000 shares yield 900 lamports gross, so a 1% fee is 9 lamports.
        assert_eq!(
            calculate_lamports_for_sell(9_000, 1_000, 100, 891).unwrap(),
            (891, 9)
        );
        assert_eq!(
            calculate_lamports_for_sell(9_000, 1_000, 100, 892).unwrap_err(),
            error!(MarketError::SlippageExceeded)
        );
    }

    #[test]
    fn fee_rounds_down_and_handles_large_amounts() {
        assert_eq!(deduct_fee(99, 100).unwrap(), (99, 0));
        assert_eq!(deduct_fee(u64::MAX, 100).unwrap().1, u64::MAX / 100);
    }

    #[test]
    fn cost_basis_full_position_sale_does_not_divide_by_zero() {
        // Selling the whole position used to divide by the post-sale share
        // count (zero) and fail with DivisionByZero.
        assert_eq!(cost_basis_for_sale(1_000, 50, 50).unwrap(), 1_000);
    }

    #[test]
    fn cost_basis_partial_sale_is_pro_rata() {
        assert_eq!(cost_basis_for_sale(1_000, 25, 100).unwrap(), 250);
    }

    #[test]
    fn cost_basis_large_values_do_not_overflow() {
        // u64 * u64 would overflow; the u128 intermediate must not.
        let invested = 5_000_000_000_000u64;
        assert_eq!(
            cost_basis_for_sale(invested, 4_000_000_000, 8_000_000_000).unwrap(),
            invested / 2
        );
    }

    #[test]
    fn cost_basis_rejects_empty_position() {
        assert!(cost_basis_for_sale(1_000, 1, 0).is_err());
    }

    #[test]
    fn trading_open_before_deadline() {
        assert!(trading_open(1_000, 1_001));
        assert!(trading_open(0, 3_600));
    }

    #[test]
    fn trading_closed_at_deadline() {
        assert!(!trading_open(1_000, 1_000));
    }

    #[test]
    fn trading_closed_after_deadline() {
        assert!(!trading_open(1_001, 1_000));
        assert!(!trading_open(i64::MAX, 1_000));
    }
}

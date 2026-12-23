use anchor_lang::prelude::*;

use crate::constants::*;
use crate::errors::MarketError;
use crate::events::*;
use crate::state::*;

#[derive(Accounts)]
pub struct RemoveLiquidity<'info> {
    #[account(mut)]
    pub provider: Signer<'info>,

    pub market: Account<'info, MarketAccount>,

    #[account(
        mut,
        seeds = [POOL_SEED, market.key().as_ref()],
        bump = liquidity_pool.bump,
    )]
    pub liquidity_pool: Account<'info, LiquidityPoolAccount>,

    #[account(
        mut,
        seeds = [LP_POSITION_SEED, liquidity_pool.key().as_ref(), provider.key().as_ref()],
        bump = lp_position.bump,
        constraint = lp_position.owner == provider.key(),
    )]
    pub lp_position: Account<'info, LPPositionAccount>,

    pub system_program: Program<'info, System>,
}

pub fn handler(ctx: Context<RemoveLiquidity>, lp_tokens: u64) -> Result<()> {
    require!(lp_tokens > 0, MarketError::InvalidLPTokens);
    require!(
        ctx.accounts.lp_position.lp_tokens >= lp_tokens,
        MarketError::InvalidLPTokens
    );

    let pool = &mut ctx.accounts.liquidity_pool;
    let lp_position = &mut ctx.accounts.lp_position;

    // Calculate share of pool
    let total_value: u64 = pool.reserves.iter().sum();
    let amount = (lp_tokens as u128)
        .checked_mul(total_value as u128)
        .ok_or(MarketError::MathOverflow)?
        .checked_div(pool.lp_token_supply as u128)
        .ok_or(MarketError::DivisionByZero)? as u64;

    // Update LP position
    lp_position.lp_tokens = lp_position
        .lp_tokens
        .checked_sub(lp_tokens)
        .ok_or(MarketError::MathOverflow)?;
    lp_position.last_updated = Clock::get()?.unix_timestamp;

    // Update pool
    pool.lp_token_supply = pool
        .lp_token_supply
        .checked_sub(lp_tokens)
        .ok_or(MarketError::MathOverflow)?;

    debit_reserves(&mut pool.reserves, amount)?;

    pool.sub_lamports(amount)?;
    ctx.accounts.provider.add_lamports(amount)?;

    emit!(LiquidityRemoved {
        market: ctx.accounts.market.key(),
        provider: ctx.accounts.provider.key(),
        lp_tokens_burned: lp_tokens,
        amount_received: amount,
        timestamp: Clock::get()?.unix_timestamp,
    });

    msg!(
        "Liquidity removed: {} LP tokens burned, {} lamports received",
        lp_tokens,
        amount
    );

    Ok(())
}

fn debit_reserves(reserves: &mut [u64], amount: u64) -> Result<()> {
    let share = amount
        .checked_div(reserves.len() as u64)
        .ok_or(MarketError::DivisionByZero)?;
    let mut remaining = amount;
    // Keep the even split where possible, then take rounding and shortfalls
    // from the first reserves with funds. Repeated burns can deplete reserve 0.
    for limit in [share, u64::MAX] {
        for reserve in reserves.iter_mut() {
            let debit = (*reserve).min(limit).min(remaining);
            *reserve = reserve
                .checked_sub(debit)
                .ok_or(MarketError::InsufficientLiquidity)?;
            remaining = remaining
                .checked_sub(debit)
                .ok_or(MarketError::MathOverflow)?;
            if remaining == 0 {
                return Ok(());
            }
        }
    }
    err!(MarketError::InsufficientLiquidity)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn repeated_withdrawals_debit_exact_amount_even_if_first_reserve_runs_out() {
        let mut reserves = [4, 3, 3];
        debit_reserves(&mut reserves, 5).unwrap();
        assert_eq!(reserves, [1, 2, 2]);
        debit_reserves(&mut reserves, 2).unwrap();
        assert_eq!(reserves, [0, 1, 2]);
        debit_reserves(&mut reserves, 3).unwrap();
        assert_eq!(reserves, [0, 0, 0]);
    }
}

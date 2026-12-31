// Every instruction module exposes a `handler` fn; the glob re-exports are
// only needed for the Accounts structs Anchor generates code against.
#![allow(ambiguous_glob_reexports)]

pub mod add_liquidity;
pub mod close_market;
pub mod execute_trade;
pub mod initialize_market;
pub mod remove_liquidity;
pub mod set_resolution;
pub mod update_market_state;

pub use add_liquidity::*;
pub use close_market::*;
pub use execute_trade::*;
pub use initialize_market::*;
pub use remove_liquidity::*;
pub use set_resolution::*;
pub use update_market_state::*;

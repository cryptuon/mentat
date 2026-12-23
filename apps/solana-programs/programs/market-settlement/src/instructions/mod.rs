// Every instruction module exposes a `handler` fn; the glob re-exports are
// only needed for the Accounts structs Anchor generates code against.
#![allow(ambiguous_glob_reexports)]

pub mod claim_payout;
pub mod finalize_market;
pub mod open_dispute;
pub mod resolve_dispute;
pub mod resolve_market;
pub mod submit_proof;
pub mod verify_proof;

pub use claim_payout::*;
pub use finalize_market::*;
pub use open_dispute::*;
pub use resolve_dispute::*;
pub use resolve_market::*;
pub use submit_proof::*;
pub use verify_proof::*;

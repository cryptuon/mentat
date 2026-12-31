import { BorshCoder, type Idl } from "@anchor-lang/core";
import { assert } from "chai";
import { readFileSync } from "node:fs";
import * as anchor from "@anchor-lang/core";
import { strict as strictAssert } from "node:assert";

function webIdl(name: string): Idl {
  return JSON.parse(readFileSync(`../web/src/idl/${name}.json`, "utf8"));
}

describe("Anchor client", () => {
  it("encodes instructions for distinct factory and settlement programs", () => {
    const factory = webIdl("market_factory");
    const settlement = webIdl("market_settlement");
    assert.notEqual(factory.address, settlement.address);
    for (const [idl, name] of [
      [factory, "update_market_state"],
      [settlement, "resolve_market"],
    ] as const) {
      const coder = new BorshCoder(idl);
      const ix = idl.instructions.find((ix) => ix.name === name)!;
      const data = coder.instruction.encode(name, { [ix.args[0].name]: 1 });
      assert.deepEqual([...data], [...ix.discriminator, 1]);
    }
  });
});

// Local validator only. The two on-chain deadlines each take about an hour.
describe("Market resolution", function () {
  this.timeout(3 * 60 * 60 * 1000);
  const provider = anchor.AnchorProvider.env();
  anchor.setProvider(provider);
  const factory = anchor.workspace.MarketFactory;
  const settlement = anchor.workspace.MarketSettlement;
  const creator = provider.wallet.publicKey;
  const systemProgram = anchor.web3.SystemProgram.programId;
  const marketFactoryProgram = factory.programId;
  const pda = (program: anchor.Program, seed: string, ...keys: Buffer[]) =>
    anchor.web3.PublicKey.findProgramAddressSync(
      [Buffer.from(seed), ...keys], program.programId
    )[0];

  async function now() {
    const clock = await provider.connection.getAccountInfo(anchor.web3.SYSVAR_CLOCK_PUBKEY);
    return Number(clock.data.readBigInt64LE(32));
  }

  async function waitUntil(deadline: number) {
    for (;;) {
      const remaining = deadline - await now();
      if (remaining <= 0) return;
      await new Promise(resolve => setTimeout(resolve, remaining * 1000));
    }
  }

  async function fixture() {
    const id = new anchor.BN(Date.now());
    const market = pda(factory, "market", id.toArrayLike(Buffer, "le", 8));
    const liquidityPool = pda(factory, "pool", market.toBuffer());
    const feeVault = pda(factory, "fee_vault", market.toBuffer());
    const resolution = pda(settlement, "resolution", market.toBuffer());
    const proof = pda(settlement, "proof", market.toBuffer(), Buffer.alloc(8));
    const deadline = (await now()) + 3610;
    const deposit = new anchor.BN(1_000_000);
    const lpPosition = pda(factory, "lp_position", liquidityPool.toBuffer(), creator.toBuffer());
    const accounts = { market, creator, liquidityPool, feeVault, systemProgram };
    const read = () => factory.account.marketAccount.fetch(market);
    const update = (state: number) => factory.methods.updateMarketState(state)
      .accountsStrict({ market, authority: creator }).rpc();
    const resolve = (winner: number) => settlement.methods.resolveMarket(winner)
      .accountsStrict({ market, resolution, proof, resolver: creator, marketFactoryProgram }).rpc();
    const finalize = () => settlement.methods.finalizeMarket()
      .accountsStrict({ market, resolution, marketFactoryProgram }).rpc();

    await factory.methods.initializeMarket(id, "Local test?", ["Yes", "No"], 0,
      new anchor.BN(deadline), deposit).accountsStrict({ ...accounts, lpPosition }).rpc();
    strictAssert.deepEqual((await read()).state, { active: {} });
    return { market, liquidityPool, feeVault, resolution, proof, deadline, deposit,
      lpPosition, accounts, read, update, resolve, finalize };
  }

  it("blocks creator resolution and closure after a trade", async () => {
    const { market, liquidityPool, feeVault, resolution, proof, accounts, update, resolve } = await fixture();
    const position = pda(factory, "position", market.toBuffer(), creator.toBuffer());
    await factory.methods.executeTrade(0, new anchor.BN(100_000), true, new anchor.BN(1))
      .accountsStrict({ market, liquidityPool, feeVault, trader: creator, position, systemProgram }).rpc();
    await strictAssert.rejects(update(5), /InvalidStateTransition/);
    await strictAssert.rejects(factory.methods.closeMarket().accountsStrict(accounts).rpc(), /MarketNotSettled/);
    await settlement.methods.submitProof("local fixture", 1)
      .accountsStrict({ market, resolution, proof, submitter: creator, systemProgram }).rpc();
    await settlement.methods.verifyProof(new anchor.BN(0), true)
      .accountsStrict({ market, resolution, proof, verifier: creator }).rpc();
    await strictAssert.rejects(resolve(1), /CreatorCannotResolve/);
  });

  it("resolves by signed CPI, settles after disputes and closes once the creator withdraws the seed", async () => {
    const { market, liquidityPool, resolution, proof, deadline, lpPosition, accounts,
      read, update, resolve, finalize } = await fixture();
    await strictAssert.rejects(factory.methods.setResolution(1)
      .accountsStrict({ market, resolution: creator }).rpc(), /ConstraintSeeds|ConstraintOwner/);

    await settlement.methods.submitProof("local fixture", 1)
      .accountsStrict({ market, resolution, proof, submitter: creator, systemProgram }).rpc();
    await strictAssert.rejects(resolve(1), /ProofNotVerified/);
    await settlement.methods.verifyProof(new anchor.BN(0), true)
      .accountsStrict({ market, resolution, proof, verifier: creator }).rpc();
    await strictAssert.rejects(resolve(0), /InvalidOutcome/);
    await strictAssert.rejects(resolve(1), /ResolutionDeadlineNotReached/);
    await waitUntil(deadline);
    await strictAssert.rejects(update(3), /InvalidStateTransition/);
    await resolve(1);
    const resolved = await read();
    const record = await settlement.account.resolutionAccount.fetch(resolution);
    strictAssert.deepEqual(resolved.state, { resolved: {} });
    strictAssert.equal(resolved.winningOutcome, 1);
    strictAssert.equal(record.winningOutcome, 1);
    assert(resolved.resolvedAt.gte(new anchor.BN(deadline)));
    await strictAssert.rejects(resolve(1), /MarketAlreadyResolved/);
    assert(resolved.resolvedAt.eq(record.resolvedAt));
    await strictAssert.rejects(update(4), /InvalidStateTransition/);
    await strictAssert.rejects(finalize(), /SettlementDeadlineNotPassed/);
    await waitUntil(record.settlementDeadline.toNumber() + 1);
    await finalize();
    strictAssert.deepEqual((await read()).state, { settled: {} });
    await strictAssert.rejects(update(5), /InvalidStateTransition/);
    const { lpTokens } = await factory.account.lpPositionAccount.fetch(lpPosition);
    await factory.methods.removeLiquidity(lpTokens).accountsStrict({
      provider: creator, market, liquidityPool, lpPosition, systemProgram,
    }).rpc();
    await factory.methods.closeMarket().accountsStrict(accounts).rpc();
    strictAssert.deepEqual((await read()).state, { closed: {} });
  });
});

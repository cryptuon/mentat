import { BorshCoder, type Idl } from "@anchor-lang/core";
import { assert } from "chai";
import { readFileSync } from "node:fs";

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

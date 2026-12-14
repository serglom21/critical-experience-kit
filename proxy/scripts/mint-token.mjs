#!/usr/bin/env node
// Mint a token for one person. Usage: node scripts/mint-token.mjs <name>
// Prints the token (give it to that person, once) and the hash entry to add to the
// CE_PROXY_TOKENS env var in Vercel. Only the hash is stored server-side.
import { randomBytes } from "node:crypto";
import { sha256hex } from "../lib/proxy.js";

const name = process.argv[2];
if (!name || !/^[A-Za-z0-9._@-]{1,64}$/.test(name)) {
  console.error("usage: node scripts/mint-token.mjs <name>   (letters, digits, . _ @ -)");
  process.exit(2);
}
const token = "cep_" + randomBytes(24).toString("base64url");
console.log(`token for ${name} (send it to them privately; it is not stored anywhere):\n  ${token}\n`);
console.log(`add to CE_PROXY_TOKENS in Vercel (merge into the existing JSON object):\n  "${name}": "${sha256hex(token)}"`);

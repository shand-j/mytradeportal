/**
 * Lightweight YAML syntax check for Maestro flows.
 *
 * Does not require the Maestro CLI; it parses every *.yaml under maestro/
 * and fails on malformed YAML. Use `maestro test` for semantic validation.
 */

import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";

const YAML = await import("js-yaml");

function* walk(dir) {
  for (const entry of readdirSync(dir)) {
    const path = join(dir, entry);
    const stat = statSync(path);
    if (stat.isDirectory()) {
      yield* walk(path);
    } else if (path.endsWith(".yaml") || path.endsWith(".yml")) {
      yield path;
    }
  }
}

let errors = 0;
for (const path of walk("maestro")) {
  try {
    YAML.loadAll(readFileSync(path, "utf-8"));
  } catch (err) {
    errors++;
    console.error(`${path}: ${err.message}`);
  }
}

if (errors > 0) {
  process.exit(1);
}
console.log("Maestro YAML syntax OK");

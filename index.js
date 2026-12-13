import { readFile } from "node:fs/promises";
import { join, sep } from "node:path";
import { fileURLToPath } from "node:url";

const SKILL_NAMES = [
  "econ-research",
  "econ-literature",
  "econ-data",
  "econ-stata",
  "econ-paper",
];
const PROVIDER = "dsh-econ-paper";
// Lower rank wins duplicate names within the same registry layer. Project
// skills (100/200) still override; user-level copies (400/500) do not.
const RANK = 300;
const FRONTMATTER = /^---\r?\n([\s\S]*?)\r?\n---(?:\r?\n|$)/u;

function parseSkill(raw, path) {
  const match = FRONTMATTER.exec(raw);
  if (!match) throw new Error(`${path} has no YAML frontmatter`);
  const line = match[1].split(/\r?\n/u).find((l) => /^description\s*:/iu.test(l));
  if (!line) throw new Error(`${path} has no description`);
  const description = line
    .replace(/^description\s*:\s*/iu, "")
    .trim()
    .replace(/^["']|["']$/gu, "");
  if (!description) throw new Error(`${path} has an empty description`);
  return { description, content: raw.slice(match[0].length).trim() };
}

function persistentFailure(error) {
  const code = error instanceof Error && "code" in error ? error.code : undefined;
  return code === "ENOENT" || code === "ENOTDIR";
}

/**
 * Register the five economics skills from this package's `skills/` directory.
 * The provider reads each SKILL.md on discovery and on load, so updating the
 * package files and recomposing the profile updates the skills without
 * reinstalling or restarting the whole application.
 */
function apply(ctx) {
  const assetRoot = fileURLToPath(new URL("./skills/", import.meta.url));
  const reported = new Map();

  async function readSkill(name, signal) {
    const path = join(assetRoot, name, "SKILL.md");
    let raw;
    try {
      raw = await readFile(path, { encoding: "utf8", signal });
    } catch (error) {
      if (signal?.aborted === true) throw error;
      return failed(name, error, persistentFailure(error), path);
    }
    try {
      return { kind: "loaded", ...parseSkill(raw, path) };
    } catch (error) {
      return failed(name, error, true, path);
    }
  }

  function failed(name, error, persistent, path) {
    const text = String(error);
    if (reported.get(name) !== text) {
      reported.set(name, text);
      const logger = ctx.logger;
      if (logger?.warn) logger.warn(`dsh-econ-paper: ${name} unavailable (${path}): ${text}`);
    }
    return { kind: "failed", error, persistent };
  }

  ctx.skills.registerProvider((control) => ({
    name: PROVIDER,
    async list(options) {
      const reads = await Promise.all(
        SKILL_NAMES.map(async (name) => ({ name, read: await readSkill(name, options.signal) })),
      );
      const candidates = [];
      for (const { name, read } of reads) {
        if (read.kind === "failed") continue;
        const directory = join(assetRoot, name);
        candidates.push({
          name,
          description: read.description,
          invocation: { modelInvocable: true, userInvocable: true },
          provider: PROVIDER,
          source: "plugin",
          rank: RANK,
          resourceBase: { kind: "directory", path: directory.split(sep).join("/") },
          locator: join(directory, "SKILL.md"),
        });
      }
      const complete = reads.every(({ read }) => read.kind === "loaded");
      return complete ? candidates : { candidates, complete: false };
    },
    async get(candidate, options) {
      const { rank: _rank, locator: _locator, ...summary } = candidate;
      const read = await readSkill(candidate.name, options.signal);
      if (read.kind === "failed") {
        control.invalidate();
        return undefined;
      }
      return { ...summary, content: read.content };
    },
  }));
}

const inject = ["skills"];

export { apply, inject };

#!/usr/bin/env node
// Publish dsh-econ-paper to GitHub and open the awesome-dsh-plugin listing PR.
//
// Usage (PowerShell):
//   $env:GITHUB_TOKEN = "<token>"
//   node scripts/publish-github.mjs
//
// The token needs the `repo` scope (classic) or Contents/Pull requests write
// access to the user's own repositories (fine-grained). Nothing is published
// to npm here.
import { readFile, readdir } from "node:fs/promises";
import { join, relative, extname } from "node:path";
import { fileURLToPath } from "node:url";

const API = "https://api.github.com";
const token = process.env.GITHUB_TOKEN;
if (!token) {
  console.error("GITHUB_TOKEN is not set");
  process.exit(1);
}
const root = fileURLToPath(new URL("../", import.meta.url));
const REPO = "dsh-econ-paper";
const UPSTREAM = { owner: "awesome-dsh-plugin", repo: "awesome-dsh-plugin" };

const SKIP_DIRS = new Set(["node_modules", "dist", ".git", "__pycache__"]);
const SKIP_FILES = new Set([".DS_Store", "Thumbs.db"]);

async function api(method, path, body, { allow404 = false } = {}) {
  const res = await fetch(`${API}${path}`, {
    method,
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "dsh-econ-paper-publisher",
      ...(body ? { "Content-Type": "application/json" } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  const text = await res.text();
  let data;
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = { raw: text };
  }
  if (!res.ok) {
    if (allow404 && res.status === 404) return null;
    throw new Error(`${method} ${path} -> ${res.status}: ${JSON.stringify(data).slice(0, 500)}`);
  }
  return data;
}

async function walk(dir) {
  const out = [];
  for (const entry of await readdir(dir, { withFileTypes: true })) {
    if (entry.isDirectory()) {
      if (SKIP_DIRS.has(entry.name)) continue;
      out.push(...(await walk(join(dir, entry.name))));
    } else if (entry.isFile()) {
      if (SKIP_FILES.has(entry.name) || extname(entry.name) === ".tgz") continue;
      out.push(join(dir, entry.name));
    }
  }
  return out;
}

async function main() {
  const me = await api("GET", "/user");
  const owner = me.login;
  console.log(`github user: ${owner}`);

  const htmlUrl = `https://github.com/${owner}/${REPO}`;
  let repo = await api("GET", `/repos/${owner}/${REPO}`, undefined, { allow404: true });
  if (!repo) {
    repo = await api("POST", "/user/repos", {
      name: REPO,
      description:
        "Five skills for empirical economics papers in DeepSeek Harness: literature, data, Stata and Word thesis formatting with numeric verification.",
      private: false,
      has_issues: true,
      has_wiki: false,
      has_projects: false,
      auto_init: false,
    });
    console.log(`created ${repo.html_url}`);
  } else {
    console.log(`repo already exists: ${repo.html_url}`);
  }

  // Stamp the real repository URL into package.json before uploading.
  const pkgPath = join(root, "package.json");
  const pkg = JSON.parse(await readFile(pkgPath, "utf8"));
  const repoField = { type: "git", url: `git+${htmlUrl}.git` };
  if (JSON.stringify(pkg.repository) !== JSON.stringify(repoField)) {
    pkg.repository = repoField;
    pkg.homepage = `${htmlUrl}#readme`;
    const { writeFile } = await import("node:fs/promises");
    await writeFile(pkgPath, `${JSON.stringify(pkg, null, 2)}\n`);
    console.log("stamped package.json repository/homepage");
  }

  const files = (await walk(root)).sort();
  console.log(`uploading ${files.length} files`);

  const tree = [];
  for (const file of files) {
    const path = relative(root, file).split("\\").join("/");
    const content = (await readFile(file)).toString("base64");
    const blob = await api("POST", `/repos/${owner}/${REPO}/git/blobs`, {
      content,
      encoding: "base64",
    });
    tree.push({ path, mode: "100644", type: "blob", sha: blob.sha });
  }

  const newTree = await api("POST", `/repos/${owner}/${REPO}/git/trees`, { tree });
  const commit = await api("POST", `/repos/${owner}/${REPO}/git/commits`, {
    message: "dsh-econ-paper 1.0.0: five skills for empirical economics papers",
    tree: newTree.sha,
    parents: [],
  });
  const ref = await api("GET", `/repos/${owner}/${REPO}/git/refs/heads/main`, undefined, {
    allow404: true,
  });
  if (!ref) {
    await api("POST", `/repos/${owner}/${REPO}/git/refs`, {
      ref: "refs/heads/main",
      sha: commit.sha,
    });
  } else {
    await api("PATCH", `/repos/${owner}/${REPO}/git/refs/heads/main`, {
      sha: commit.sha,
      force: true,
    });
  }
  console.log(`default branch main -> ${commit.sha.slice(0, 8)}`);

  await api("PATCH", `/repos/${owner}/${REPO}`, {
    description:
      "Five skills for empirical economics papers in DeepSeek Harness: literature, data, Stata and Word thesis formatting with numeric verification.",
    homepage: `${htmlUrl}#readme`,
  });
  await api("PUT", `/repos/${owner}/${REPO}/topics`, {
    names: ["dsh-plugin", "dsh", "deepseek-harness", "economics", "stata", "thesis"],
  });
  console.log(`topics set: ${htmlUrl}`);

  // Listing PR against the curated catalog.
  const entryName = `${owner}__${REPO}.yml`;
  const entrySource = await readFile(join(root, "submission", "awesome-dsh-plugin.yml"), "utf8");
  if (entrySource.includes("OWNER")) {
    throw new Error("submission/awesome-dsh-plugin.yml still contains OWNER");
  }

  let fork = await api("GET", `/repos/${owner}/${UPSTREAM.repo}`, undefined, { allow404: true });
  if (!fork || fork.parent?.full_name !== `${UPSTREAM.owner}/${UPSTREAM.repo}`) {
    console.log("forking awesome-dsh-plugin ...");
    await api("POST", `/repos/${UPSTREAM.owner}/${UPSTREAM.repo}/forks`, { default_branch_only: true });
    for (let i = 0; i < 30; i += 1) {
      await new Promise((r) => setTimeout(r, 3000));
      fork = await api("GET", `/repos/${owner}/${UPSTREAM.repo}`, undefined, { allow404: true });
      if (fork?.parent?.full_name === `${UPSTREAM.owner}/${UPSTREAM.repo}`) break;
    }
  }
  if (!fork?.parent) throw new Error("fork of awesome-dsh-plugin is not ready");

  const upstreamMain = await api(
    "GET",
    `/repos/${UPSTREAM.owner}/${UPSTREAM.repo}/git/ref/heads/main`,
  );
  const branch = "add-dsh-econ-paper";
  const existing = await api("GET", `/repos/${owner}/${UPSTREAM.repo}/git/ref/heads/${branch}`, undefined, {
    allow404: true,
  });
  if (!existing) {
    await api("POST", `/repos/${owner}/${UPSTREAM.repo}/git/refs`, {
      ref: `refs/heads/${branch}`,
      sha: upstreamMain.object.sha,
    });
  }

  const body = [
    "Adds **dsh-econ-paper** — one DSH bundle that registers five skills for empirical economics papers.",
    "",
    "| Skill | Covers |",
    "|---|---|",
    "| `econ-research` | scoping, workflow gates, project scaffold |",
    "| `econ-literature` | OpenAlex/Crossref search, CNKI/RIS/EndNote/BibTeX import, GB/T 7714 · APA · Chicago · AEA |",
    "| `econ-data` | CSMAR/Wind/NBS export conversion, cleaning, panel, IV |",
    "| `econ-stata` | reghdfe/ivreg2/ivreghdfe do-files, esttab tables, numeric reconciliation |",
    "| `econ-paper` | any school Word template, md→docx, three-line tables, numeric verification |",
    "",
    `- Repository: ${htmlUrl}`,
    "- `package.json` declares `dsh.bundle` → `cordis.patch.yml` (one insert row, no build step, no runtime dependencies).",
    "- Category: `skill`.",
  ].join("\n");

  try {
    await api("PUT", `/repos/${owner}/${UPSTREAM.repo}/contents/data/plugins/${entryName}`, {
      message: `Add ${REPO}`,
      content: Buffer.from(entrySource, "utf8").toString("base64"),
      branch,
    });
  } catch (error) {
    if (!String(error).includes("already exists")) throw error;
    console.log("entry file already present on the branch; leaving it as is");
  }

  const pr = await api("POST", `/repos/${UPSTREAM.owner}/${UPSTREAM.repo}/pulls`, {
    title: `Add ${REPO}`,
    head: `${owner}:${branch}`,
    base: "main",
    body,
  });
  console.log(`PR: ${pr.html_url}`);
}

main().catch((error) => {
  console.error(error.message ?? error);
  process.exit(1);
});

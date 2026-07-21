# Exclude Internal Follow-ups from VitePress Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Keep `docs/follow-ups/**` in the repository while preventing those internal documents from being generated or indexed by the VitePress GitHub Pages site.

**Architecture:** Configure VitePress's built-in `srcExclude` glob at the site root. Verification builds the site and asserts that the internal follow-up HTML page is absent while the public site still builds successfully.

**Tech Stack:** VitePress 1.6.4, TypeScript configuration, local Node.js runtime

## Global Constraints

- Keep internal documents under `docs/follow-ups/`.
- Exclude every file matched by `follow-ups/**` from VitePress source discovery.
- Do not change sidebar or navigation entries.
- Do not commit or push unless the user requests it separately.

---

### Task 1: Exclude the Internal Follow-up Directory

**Files:**
- Modify: `docs/.vitepress/config.mts`
- Verify: `docs/follow-ups/2026-07-14-comem-entity-model-and-workflow-enforcement-gaps.md`

**Interfaces:**
- Consumes: VitePress `UserConfig.srcExclude: string[]`
- Produces: A public build that ignores `docs/follow-ups/**`

- [x] **Step 1: Verify the current build exposes the internal page**

Run:

```bash
node node_modules/vitepress/bin/vitepress.js build docs
test -f docs/.vitepress/dist/follow-ups/2026-07-14-comem-entity-model-and-workflow-enforcement-gaps.html
```

Expected before the change: the build succeeds and `test -f` returns exit code `0`, proving the internal page is currently published.

- [x] **Step 2: Add the directory exclusion**

Add the following property to the root `defineConfig` object in `docs/.vitepress/config.mts`:

```ts
srcExclude: ['follow-ups/**'],
```

- [x] **Step 3: Build and verify the page is excluded**

Run:

```bash
node node_modules/vitepress/bin/vitepress.js build docs
test ! -e docs/.vitepress/dist/follow-ups/2026-07-14-comem-entity-model-and-workflow-enforcement-gaps.html
```

Expected after the change: the VitePress build succeeds and the negative existence check returns exit code `0`.

- [x] **Step 4: Verify the change scope**

Run:

```bash
git diff --check
git diff -- docs/.vitepress/config.mts
git status --short
```

Expected: no whitespace errors; the VitePress configuration contains only the `srcExclude` addition; pre-existing unrelated workspace changes remain untouched.

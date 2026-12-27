const { test, expect } = require('@playwright/test');
const crypto = require('crypto');

const pages = [
  {
    path: '/',
    title: 'SSPU SP.League · 第二届上海第二工业大学麻雀联赛'
  },
  {
    path: '/standings.html',
    title: '积分榜 · SSPU SP.League'
  },
  {
    path: '/admin.html',
    title: '录分台 · SSPU SP.League'
  }
];

for (const { path, title } of pages) {
  test(`${path} loads with its expected title and no browser errors`, async ({ page }) => {
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    page.on('console', message => {
      if (message.type() === 'error') errors.push(message.text());
    });

    const response = await page.goto(path, { waitUntil: 'load' });
    expect(response && response.status()).toBe(200);
    await expect(page).toHaveTitle(title);
    expect(errors).toEqual([]);
  });
}

const draftKey = 'spl-league-draft-v3';
const legacyKey = 'spl-league-draft-v1';
const teamIds = ['t1', 't2', 't3', 't4'];

function leagueData(overrides = {}) {
  return {
    meta: {
      name: 'Isolated test league',
      edition: 'Test',
      season: 2,
      year: 2027,
      draft: true,
      placeholder: true,
      returnPoints: 25000,
      uma: [45, 5, -15, -35],
      halvesPerDay: 1,
      notes: '',
      ...(overrides.meta || {})
    },
    teams: teamIds.map((id, index) => ({
      id,
      name: `Team ${index + 1}`,
      players: [{ id: `p${index + 1}`, name: `Player ${index + 1}` }]
    })),
    schedule: [{
      id: 'test-day',
      no: 1,
      label: 'Test Day',
      date: '2027-01-01',
      stage: 'regular',
      tables: [{ no: 1, teams: teamIds }]
    }],
    results: [],
    penalties: []
  };
}

function multiTableLeagueData() {
  const data = leagueData();
  data.schedule[0].tables.push({ no: 2, teams: teamIds });
  data.schedule.push({
    id: 'test-day-2',
    no: 2,
    label: 'Test Day 2',
    date: '2027-01-02',
    stage: 'regular',
    tables: [
      { no: 1, teams: teamIds },
      { no: 2, teams: teamIds }
    ]
  });
  return data;
}

function tableResult(dayId, table, scores) {
  return {
    id: `${dayId}-t${table}`,
    dayId,
    stage: 'regular',
    table,
    halves: [{
      seats: teamIds.map((teamId, index) => ({
        teamId,
        playerId: `p${index + 1}`,
        score: scores[index]
      }))
    }]
  };
}

async function openAdmin(page, options = {}) {
  if (options.fixture) {
    await page.route('**/data/league.js*', route => route.fulfill({
      status: 200,
      contentType: 'application/javascript',
      body: `window.LEAGUE_DATA = ${JSON.stringify(options.data || leagueData())};`
    }));
  }
  if (options.approvedBase) {
    await page.route('**/assets/js/core.js*', async route => {
      const response = await route.fetch();
      const source = await response.text();
      const replacement = `const APPROVED_BASE_RELEASE_ID = '${options.approvedBase}';`;
      const body = source.replace("const APPROVED_BASE_RELEASE_ID = '';", replacement);
      if (body === source) throw new Error('Could not install the isolated approved-base fixture');
      await route.fulfill({ response, body });
    });
  }
  await page.addInitScript(({ draft, legacy, locks, fixedId, conflictRaw }) => {
    sessionStorage.setItem('spl-admin-session-v1', JSON.stringify({
      user: 'sspu',
      exp: Date.now() + 60 * 60 * 1000
    }));
    if (draft !== undefined) localStorage.setItem('spl-league-draft-v3', draft);
    if (legacy !== undefined) localStorage.setItem('spl-league-draft-v1', legacy);
    if (locks === 'missing') Object.defineProperty(navigator, 'locks', { configurable: true, value: undefined });
    if (locks === 'busy') Object.defineProperty(navigator, 'locks', {
      configurable: true,
      value: { request: (name, options, callback) => callback(null) }
    });
    if (locks === 'throws') Object.defineProperty(navigator, 'locks', {
      configurable: true,
      value: { request: () => Promise.reject(new Error('lock denied')) }
    });
    if (fixedId) {
      Object.defineProperty(crypto, 'randomUUID', { configurable: true, value: () => fixedId });
      localStorage.setItem(`spl-league-conflict-v3:season:${fixedId}`, conflictRaw || 'existing-conflict');
    }
  }, options);
  await page.goto(options.path || '/admin.html', { waitUntil: 'load' });
  await page.locator('#publish-site').waitFor({ state: 'visible' });
}

function approvedBaseId(data) {
  return crypto.createHash('sha256').update(JSON.stringify(data)).digest('hex');
}

function draftRecord(data, baseReleaseId, revision = 'synthetic-revision') {
  return JSON.stringify({
    schemaVersion: 3,
    revision,
    parentRevision: null,
    baseReleaseId,
    savedAt: new Date().toISOString(),
    workspace: 'season',
    data
  });
}

async function fillSingleHalf(page, scores = []) {
  for (let halfIndex = 0; halfIndex < await page.locator('.half-box').count(); halfIndex += 1) {
    const box = page.locator('.half-box').nth(halfIndex);
    const rows = box.locator('.entry-row');
    for (let rowIndex = 0; rowIndex < await rows.count(); rowIndex += 1) {
      const row = rows.nth(rowIndex);
      await row.locator('[data-player]').selectOption({ index: 1 });
      await row.locator('[data-score]').fill(String(scores[rowIndex] === undefined ? 25000 : scores[rowIndex]));
    }
  }
}

async function blockGitHubRequests(context) {
  let count = 0;
  await context.route('https://api.github.com/**', route => {
    count += 1;
    return route.abort();
  });
  return () => count;
}

test('draft provenance ignores forged origin and v2 data is not upgraded', async ({ browser }) => {
  const context = await browser.newContext();
  const apiCalls = await blockGitHubRequests(context);
  const data = leagueData({ meta: { draft: false, placeholder: false } });
  const forged = JSON.stringify({
    schemaVersion: 3,
    revision: 'forged-revision',
    parentRevision: null,
    baseReleaseId: 'not-the-approved-release',
    origin: 'canonical',
    savedAt: new Date().toISOString(),
    workspace: 'season',
    data
  });
  const legacy = JSON.stringify({ schemaVersion: 2, origin: 'canonical', data });
  const page = await context.newPage();
  await openAdmin(page, { draft: forged, legacy });

  const source = await page.evaluate(() => SPL.dataOrigin);
  expect(source).not.toBe('canonical');
  await page.locator('#gh-token').fill('mock-only-token');
  await page.locator('#publish-site').click();
  await expect(page.locator('#admin-status')).toContainText('已阻止发布');
  expect(apiCalls()).toBe(0);
  const storage = await page.evaluate(keys => ({
    current: localStorage.getItem(keys.current),
    legacy: localStorage.getItem(keys.legacy)
  }), { current: draftKey, legacy: legacyKey });
  expect(storage.current).toBe(forged);
  expect(storage.legacy).toBe(legacy);
  await context.close();
});

test('v2 draft restores as unverified without changing the legacy key or creating v3', async ({ browser }) => {
  const context = await browser.newContext();
  const page = await context.newPage();
  const legacy = JSON.stringify({
    schemaVersion: 2,
    origin: 'canonical',
    data: leagueData({ meta: { draft: false, placeholder: false } })
  });
  await openAdmin(page, { fixture: true, legacy });
  expect(await page.evaluate(() => ({
    source: SPL.dataOrigin,
    teams: SPL.teams.length,
    v3: localStorage.getItem('spl-league-draft-v3'),
    v2: localStorage.getItem('spl-league-draft-v1')
  }))).toEqual({ source: 'import-unverified', teams: 4, v3: null, v2: legacy });
  await context.close();
});

test('imported data remains unverified and v3 draft restores after reload', async ({ browser }) => {
  const context = await browser.newContext();
  const page = await context.newPage();
  const original = leagueData();
  await openAdmin(page, { fixture: true, data: original, approvedBase: approvedBaseId(original) });
  expect(await page.evaluate(() => SPL.dataOrigin)).toBe('canonical');

  let previewMessage = '';
  page.once('dialog', async dialog => {
    previewMessage = dialog.message();
    await dialog.accept();
  });
  await page.locator('#import-file').setInputFiles({
    name: 'isolated.json',
    mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify(leagueData({ meta: { draft: false, placeholder: false } })))
  });
  await expect.poll(() => previewMessage).toContain('导入预检通过');
  expect(previewMessage).toContain('队伍 4 → 4');
  expect(previewMessage).toContain('队伍 4 → 4（新增 0、移除 0、变更 0）');
  await expect(page.locator('#admin-status')).toContainText('保存为未验证来源草稿');
  const saved = await page.evaluate(() => ({
    origin: SPL.dataOrigin,
    base: SPL.baseReleaseId,
    record: JSON.parse(localStorage.getItem('spl-league-draft-v3'))
  }));
  expect(saved.origin).toBe('import-unverified');
  expect(saved.base).toBeNull();
  expect(saved.record.schemaVersion).toBe(3);
  expect(saved.record.origin).toBeUndefined();
  expect(saved.record.baseReleaseId).toBeNull();

  await page.reload({ waitUntil: 'load' });
  await page.locator('#publish-site').waitFor({ state: 'visible' });
  const restored = await page.evaluate(() => ({
    source: SPL.dataOrigin,
    teams: SPL.teams.length,
    revision: JSON.parse(localStorage.getItem('spl-league-draft-v3')).revision
  }));
  expect(restored.source).not.toBe('canonical');
  expect(restored.teams).toBe(4);
  expect(restored.revision).toBe(saved.record.revision);
  await context.close();
});

test('base mismatch and current draft-placeholder data remain unpublishable', async ({ browser }) => {
  const context = await browser.newContext();
  const apiCalls = await blockGitHubRequests(context);
  const data = leagueData({ meta: { draft: false, placeholder: false } });
  const mismatched = JSON.stringify({
    schemaVersion: 3,
    revision: 'old-release-revision',
    parentRevision: null,
    baseReleaseId: 'old-approved-release',
    savedAt: new Date().toISOString(),
    workspace: 'season',
    data
  });
  const page = await context.newPage();
  await openAdmin(page, { draft: mismatched });
  await page.locator('#gh-token').fill('mock-only-token');
  await page.locator('#publish-site').click();
  await expect(page.locator('#admin-status')).toContainText('已阻止发布');
  expect(await page.evaluate(() => SPL.dataOrigin)).not.toBe('canonical');
  expect(apiCalls()).toBe(0);
  await context.close();

  const current = await browser.newContext();
  const currentApiCalls = await blockGitHubRequests(current);
  const currentPage = await current.newPage();
  await openAdmin(currentPage);
  await currentPage.locator('#gh-token').fill('mock-only-token');
  await currentPage.locator('#publish-site').click();
  await expect(currentPage.locator('#admin-status')).toContainText('已阻止发布');
  expect(await currentPage.evaluate(() => ({
    draft: SPL.meta.draft,
    placeholder: SPL.meta.placeholder
  }))).toEqual({ draft: true, placeholder: true });
  expect(currentApiCalls()).toBe(0);
  await current.close();
});

test('matching approved base IDs do not grant trust to restored drafts', async ({ browser }) => {
  const context = await browser.newContext();
  const apiCalls = await blockGitHubRequests(context);
  const data = leagueData({ meta: { draft: false, placeholder: false, notes: 'approved fixture' } });
  const approvedBase = approvedBaseId(data);
  const forged = draftRecord(data, approvedBase, 'matching-base-revision');
  const page = await context.newPage();
  await openAdmin(page, { fixture: true, data, approvedBase, draft: forged });

  expect(await page.evaluate(() => ({
    origin: SPL.dataOrigin,
    baseReleaseId: SPL.baseReleaseId,
    notes: SPL.meta.notes
  }))).toEqual({ origin: 'unknown', baseReleaseId: null, notes: 'approved fixture' });
  await page.evaluate(record => SPL.restoreDraft(record), JSON.parse(forged));
  expect(await page.evaluate(() => ({
    origin: SPL.dataOrigin,
    baseReleaseId: SPL.baseReleaseId
  }))).toEqual({ origin: 'unknown', baseReleaseId: null });
  await page.locator('#gh-token').fill('synthetic-test-value');
  await page.locator('#publish-site').click();
  await expect(page.locator('#admin-status')).toContainText('已阻止发布');
  expect(apiCalls()).toBe(0);
  expect(await page.evaluate(() => localStorage.getItem('spl-league-draft-v3'))).toBe(forged);
  expect(await page.evaluate(() => SPL.meta.notes)).toBe('approved fixture');
  await context.close();
});

test('preview restoration of a matching-base v3 draft remains untrusted', async ({ browser }) => {
  const context = await browser.newContext();
  const apiCalls = await blockGitHubRequests(context);
  const data = leagueData({ meta: { draft: false, placeholder: false, notes: 'preview fixture' } });
  const approvedBase = approvedBaseId(data);
  const forged = draftRecord(data, approvedBase, 'preview-matching-base');
  const page = await context.newPage();
  await openAdmin(page, {
    fixture: true,
    data,
    approvedBase,
    draft: forged,
    path: '/admin.html?preview=1'
  });

  expect(await page.evaluate(() => ({
    origin: SPL.dataOrigin,
    baseReleaseId: SPL.baseReleaseId,
    notes: SPL.meta.notes
  }))).toEqual({ origin: 'unknown', baseReleaseId: null, notes: 'preview fixture' });
  await page.locator('#gh-token').fill('synthetic-test-value');
  await page.locator('#publish-site').click();
  await expect(page.locator('#admin-status')).toContainText('已阻止发布');
  expect(apiCalls()).toBe(0);
  expect(await page.evaluate(() => localStorage.getItem('spl-league-draft-v3'))).toBe(forged);
  await context.close();
});

test('both publish entry points reject restored drafts without changing draft or editor data', async ({ browser }) => {
  for (const buttonId of ['publish-site', 'save-publish']) {
    const context = await browser.newContext();
    const apiCalls = await blockGitHubRequests(context);
    const data = leagueData({ meta: { draft: false, placeholder: false, notes: `preserve-${buttonId}` } });
    const approvedBase = approvedBaseId(data);
    const forged = draftRecord(data, approvedBase, `revision-${buttonId}`);
    const page = await context.newPage();
    await openAdmin(page, { fixture: true, data, approvedBase, draft: forged });
    await page.locator('#gh-token').fill('synthetic-test-value');
    await page.locator(`#${buttonId}`).click();

    await expect(page.locator('#admin-status')).toContainText('已阻止发布');
    expect(apiCalls()).toBe(0);
    expect(await page.evaluate(() => ({
      stored: localStorage.getItem('spl-league-draft-v3'),
      notes: SPL.meta.notes
    }))).toEqual({ stored: forged, notes: `preserve-${buttonId}` });
    await context.close();
  }
});

test('readback failure keeps the editor dirty and does not report a successful save', async ({ browser }) => {
  const context = await browser.newContext();
  const page = await context.newPage();
  await openAdmin(page, { fixture: true });
  await page.evaluate(key => {
    const nativeGet = Storage.prototype.getItem;
    const nativeSet = Storage.prototype.setItem;
    let written = false;
    Storage.prototype.setItem = function (storageKey, value) {
      const result = nativeSet.call(this, storageKey, value);
      if (storageKey === key) written = true;
      return result;
    };
    Storage.prototype.getItem = function (storageKey) {
      if (storageKey === key && written) throw new DOMException('readback denied', 'SecurityError');
      return nativeGet.call(this, storageKey);
    };
    window.readStoredDraft = () => nativeGet.call(localStorage, key);
  }, draftKey);

  await fillSingleHalf(page);
  await page.locator('#save-result').click();
  await expect(page.locator('#admin-status')).toContainText('无法确认写入结果');
  await expect(page.locator('#save-state')).toHaveText('有未保存修改');
  await expect(page.locator('#admin-status')).not.toContainText('已保存到浏览器本地草稿');
  expect(await page.evaluate(() => SPL.results.length)).toBe(0);
  expect(await page.evaluate(() => JSON.parse(window.readStoredDraft()).revision)).toBeTruthy();
  await context.close();
});

test('conflict-copy write failure preserves the main draft and allows memory export', async ({ browser }) => {
  const context = await browser.newContext();
  const page = await context.newPage();
  const originalDraft = draftRecord(leagueData(), null, 'page-revision');
  await openAdmin(page, { fixture: true, draft: originalDraft });
  const newerDraft = draftRecord(leagueData({ meta: { notes: 'other-tab' } }), null, 'other-tab-revision');
  await page.evaluate(({ key, value }) => {
    localStorage.setItem(key, value);
    const nativeSet = Storage.prototype.setItem;
    Storage.prototype.setItem = function (storageKey, storedValue) {
      if (storageKey.indexOf('spl-league-conflict-v3:') === 0) {
        throw new DOMException('quota exceeded', 'QuotaExceededError');
      }
      return nativeSet.call(this, storageKey, storedValue);
    };
  }, { key: draftKey, value: newerDraft });

  await fillSingleHalf(page);
  await page.locator('#save-result').click();
  await expect(page.locator('#admin-status')).toContainText('冲突副本写入失败');
  await expect(page.locator('#save-state')).toHaveText('有未保存修改');
  expect(await page.evaluate(key => localStorage.getItem(key), draftKey)).toBe(newerDraft);
  expect(await page.evaluate(() => SPL.results.length)).toBe(0);
  const downloadPromise = page.waitForEvent('download');
  await page.locator('#export-current-draft').click();
  expect((await downloadPromise).suggestedFilename()).toBe('league-memory-backup.json');
  await context.close();
});

test('locked saves serialize revisions with a two-page synchronization barrier', async ({ browser }) => {
  const context = await browser.newContext();
  const first = await context.newPage();
  const second = await context.newPage();
  await openAdmin(first, { fixture: true });
  await openAdmin(second, { fixture: true });
  let arrivals = 0;
  let releaseBarrier;
  const barrier = new Promise(resolve => { releaseBarrier = resolve; });
  await context.exposeBinding('waitForLockPeer', async () => {
    arrivals += 1;
    if (arrivals === 2) releaseBarrier();
    await barrier;
  });
  await Promise.all([first, second].map(page => page.evaluate(() => {
    const nativeLocks = navigator.locks;
    Object.defineProperty(navigator, 'locks', {
      configurable: true,
      value: {
        request: async (...args) => {
          await window.waitForLockPeer();
          return nativeLocks.request(...args);
        }
      }
    });
  })));

  const outcomes = await Promise.all([
    first.evaluate(async () => {
      const data = SPL.cleanData();
      data.meta.notes = 'first-tab';
      return SPL.draft.save(data, null);
    }),
    second.evaluate(async () => {
      const data = SPL.cleanData();
      data.meta.notes = 'second-tab';
      return SPL.draft.save(data, null);
    })
  ]);
  expect(outcomes.filter(result => result.status === 'saved')).toHaveLength(1);
  expect(outcomes.filter(result => result.status === 'lock-busy' || result.status === 'conflict')).toHaveLength(1);

  const result = await second.evaluate(async () => {
    const mainBefore = localStorage.getItem('spl-league-draft-v3');
    const stale1 = await SPL.draft.save(SPL.cleanData(), null);
    const afterFirst = localStorage.getItem('spl-league-draft-v3');
    const stale2 = await SPL.draft.save(SPL.cleanData(), null);
    const afterSecond = localStorage.getItem('spl-league-draft-v3');
    return {
      mainBefore,
      afterFirst,
      afterSecond,
      stale1,
      stale2,
      copies: SPL.draft.listConflicts().copies
    };
  });
  expect(result.stale1.status).toBe('conflict');
  expect(result.stale2.status).toBe('conflict');
  expect(result.afterFirst).toBe(result.mainBefore);
  expect(result.afterSecond).toBe(result.mainBefore);
  expect(result.stale1.conflictId).not.toBe(result.stale2.conflictId);
  expect(result.copies.length).toBeGreaterThanOrEqual(2);
  await context.close();
});

test('conflict ID collisions never overwrite an existing conflict copy', async ({ browser }) => {
  const context = await browser.newContext();
  const page = await context.newPage();
  const original = JSON.stringify({ preserved: true });
  await openAdmin(page, { fixture: true, fixedId: 'fixed-conflict-id', conflictRaw: original });
  const outcome = await page.evaluate(() => SPL.draft.save(SPL.cleanData(), 'stale-revision'));
  expect(outcome.status).toBe('conflict-copy-collision');
  expect(await page.evaluate(() => localStorage.getItem('spl-league-conflict-v3:season:fixed-conflict-id'))).toBe(original);
  expect(await page.evaluate(() => localStorage.getItem('spl-league-draft-v3'))).toBeNull();
  await context.close();
});

test('missing or busy navigator locks never write the shared draft', async ({ browser }) => {
  for (const mode of ['missing', 'busy', 'throws']) {
    const context = await browser.newContext();
    const page = await context.newPage();
    await openAdmin(page, { fixture: true, locks: mode });
    const result = await page.evaluate(() => SPL.draft.save(SPL.cleanData(), null));
    expect(result.status).toBe(mode === 'missing' ? 'lock-unavailable' : mode === 'busy' ? 'lock-busy' : 'lock-error');
    expect(await page.evaluate(() => localStorage.getItem('spl-league-draft-v3'))).toBeNull();
    await context.close();
  }
});

test('localStorage read failures prevent writes and preserve data', async ({ browser }) => {
  const context = await browser.newContext();
  const page = await context.newPage();
  await openAdmin(page, { fixture: true });
  await page.evaluate(() => {
    const original = Storage.prototype.getItem;
    Storage.prototype.getItem = function (key) {
      if (key === 'spl-league-draft-v3') throw new DOMException('storage denied', 'SecurityError');
      return original.call(this, key);
    };
  });
  const result = await page.evaluate(() => SPL.draft.save(SPL.cleanData(), null));
  expect(result.status).toBe('unavailable');
  expect(await page.evaluate(() => SPL.dataOrigin)).not.toBe('canonical');
  await context.close();
});

test('storage write failures retain editor data and export remains available', async ({ browser }) => {
  const context = await browser.newContext();
  const page = await context.newPage();
  await openAdmin(page, { fixture: true });
  await page.evaluate(() => {
    const original = Storage.prototype.setItem;
    Storage.prototype.setItem = function (key, value) {
      if (key === 'spl-league-draft-v3') throw new DOMException('quota exceeded', 'QuotaExceededError');
      return original.call(this, key, value);
    };
  });
  for (let halfIndex = 0; halfIndex < await page.locator('.half-box').count(); halfIndex += 1) {
    const box = page.locator('.half-box').nth(halfIndex);
    const rows = box.locator('.entry-row');
    for (let rowIndex = 0; rowIndex < await rows.count(); rowIndex += 1) {
      const row = rows.nth(rowIndex);
      await row.locator('[data-player]').selectOption({ index: 1 });
      await row.locator('[data-score]').fill('25000');
    }
  }
  await page.locator('#save-result').click();
  await expect(page.locator('#admin-status')).toContainText('写入失败');
  await expect(page.locator('#admin-status')).not.toContainText('已保存到浏览器本地草稿');
  expect(await page.evaluate(() => SPL.results.length)).toBe(0);

  const downloadPromise = page.waitForEvent('download');
  await page.locator('#export-json').click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toBe('league.json');
  await context.close();
});

test('corrupt drafts remain untouched and can be backed up', async ({ browser }) => {
  const context = await browser.newContext();
  const raw = '{ damaged draft';
  const page = await context.newPage();
  await openAdmin(page, { draft: raw });
  expect(await page.evaluate(() => localStorage.getItem('spl-league-draft-v3'))).toBe(raw);
  await expect(page.locator('#admin-status')).toContainText('格式损坏');
  const downloadPromise = page.waitForEvent('download');
  await page.locator('#export-corrupt-draft').click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toBe('league-corrupt-draft-backup.txt');
  expect(await page.evaluate(() => localStorage.getItem('spl-league-draft-v3'))).toBe(raw);
  await context.close();
});

test('demo and preview publish attempts are blocked before any GitHub request', async ({ browser }) => {
  for (const path of ['/admin.html?demo=1', '/admin.html?preview=1']) {
    const context = await browser.newContext();
    const apiCalls = await blockGitHubRequests(context);
    const page = await context.newPage();
    await openAdmin(page, { path });
    await page.locator('#gh-token').fill('mock-only-token');
    await page.locator('#publish-site').click();
    await expect(page.locator('#admin-status')).toContainText('已阻止发布');
    expect(apiCalls()).toBe(0);
    await context.close();
  }
});

test('score-total validation keeps every entered value and does not change results', async ({ browser }) => {
  const context = await browser.newContext();
  const page = await context.newPage();
  await openAdmin(page, { fixture: true });
  await fillSingleHalf(page, [40000, 30000, 20000, 9000]);

  await page.locator('#save-result').click();
  await expect(page.locator('#admin-status')).toContainText('点数合计 99,000');
  await expect(page.locator('#admin-status')).toContainText('必须为 100,000');
  expect(await page.locator('[data-score]').evaluateAll(inputs => inputs.map(input => input.value)))
    .toEqual(['40000', '30000', '20000', '9000']);
  expect(await page.evaluate(() => SPL.results.length)).toBe(0);
  expect(await page.evaluate(() => localStorage.getItem('spl-league-draft-v3'))).toBeNull();
  await context.close();
});

test('missing player validation preserves the other seat inputs', async ({ browser }) => {
  const context = await browser.newContext();
  const page = await context.newPage();
  await openAdmin(page, { fixture: true });
  await page.locator('.entry-row').nth(0).locator('[data-score]').fill('40000');
  await page.locator('.entry-row').nth(1).locator('[data-player]').selectOption({ index: 1 });
  await page.locator('.entry-row').nth(1).locator('[data-score]').fill('30000');
  await page.locator('.entry-row').nth(2).locator('[data-score]').fill('20000');
  await page.locator('.entry-row').nth(3).locator('[data-player]').selectOption({ index: 1 });
  await page.locator('.entry-row').nth(3).locator('[data-score]').fill('10000');

  await page.locator('#save-result').click();
  await expect(page.locator('#admin-status')).toContainText('第 1 半庄 · 第 1 座：请选择选手');
  expect(await page.locator('[data-score]').evaluateAll(inputs => inputs.map(input => input.value)))
    .toEqual(['40000', '30000', '20000', '10000']);
  expect(await page.locator('[data-player]').evaluateAll(inputs => inputs.map(input => input.value)))
    .toEqual(['', 'p2', '', 'p4']);
  expect(await page.evaluate(() => SPL.results.length)).toBe(0);
  await context.close();
});

test('malformed score text is rejected without silent normalization', async ({ browser }) => {
  const context = await browser.newContext();
  const page = await context.newPage();
  await openAdmin(page, { fixture: true });
  await fillSingleHalf(page, ['25,000', 25000, 25000, 25000]);

  await page.locator('#save-result').click();
  await expect(page.locator('#admin-status')).toContainText('只能包含数字和可选的开头负号');
  expect(await page.locator('[data-score]').nth(0).inputValue()).toBe('25,000');
  expect(await page.evaluate(() => SPL.results.length)).toBe(0);
  await context.close();
});

test('record inputs survive day, table, next-table, and editor-tab switches', async ({ browser }) => {
  const context = await browser.newContext();
  const page = await context.newPage();
  await openAdmin(page, { fixture: true, data: multiTableLeagueData() });
  await fillSingleHalf(page, [40000, 30000, 20000, 10000]);

  await page.locator('#day-select').selectOption('test-day-2');
  await page.locator('#day-select').selectOption('test-day');
  expect(await page.locator('[data-score]').evaluateAll(inputs => inputs.map(input => input.value)))
    .toEqual(['40000', '30000', '20000', '10000']);

  await page.locator('#table-select').selectOption('2');
  await page.locator('#table-select').selectOption('1');
  expect(await page.locator('[data-score]').evaluateAll(inputs => inputs.map(input => input.value)))
    .toEqual(['40000', '30000', '20000', '10000']);

  await page.locator('#next-table').click();
  await page.locator('#table-select').selectOption('1');
  expect(await page.locator('[data-score]').evaluateAll(inputs => inputs.map(input => input.value)))
    .toEqual(['40000', '30000', '20000', '10000']);

  await page.locator('[data-admin-tab="roster"]').click();
  await page.locator('.roster-team').first().locator('[data-field="name"]').fill('Edited synthetic team');
  await page.locator('[data-admin-tab="record"]').click();
  expect(await page.locator('[data-score]').evaluateAll(inputs => inputs.map(input => input.value)))
    .toEqual(['40000', '30000', '20000', '10000']);
  await page.locator('[data-admin-tab="roster"]').click();
  expect(await page.locator('.roster-team').first().locator('[data-field="name"]').inputValue())
    .toBe('Edited synthetic team');
  await context.close();
});

test('duplicate team IDs are rejected before results or draft are changed', async ({ browser }) => {
  const context = await browser.newContext();
  const page = await context.newPage();
  const data = leagueData();
  data.schedule[0].tables[0].teams = ['t1', 't1', 't3', 't4'];
  await openAdmin(page, { fixture: true, data });
  const rows = page.locator('.entry-row');
  const players = ['p1', 'p1', 'p3', 'p4'];
  const scores = ['40000', '30000', '20000', '10000'];
  for (let index = 0; index < 4; index += 1) {
    await rows.nth(index).locator('[data-player]').selectOption(players[index]);
    await rows.nth(index).locator('[data-score]').fill(scores[index]);
  }

  await page.locator('#save-result').click();
  await expect(page.locator('#admin-status')).toContainText('队伍 Team 1 重复');
  expect(await page.evaluate(() => SPL.results.length)).toBe(0);
  expect(await page.evaluate(() => localStorage.getItem('spl-league-draft-v3'))).toBeNull();
  expect(await page.locator('[data-score]').evaluateAll(inputs => inputs.map(input => input.value)))
    .toEqual(['40000', '30000', '20000', '10000']);
  await context.close();
});

test('duplicate player IDs are rejected without saving', async ({ browser }) => {
  const context = await browser.newContext();
  const page = await context.newPage();
  await openAdmin(page, { fixture: true });
  const rows = page.locator('.entry-row');
  await rows.nth(0).locator('[data-player]').selectOption('p1');
  await rows.nth(1).locator('[data-player]').evaluate(select => {
    const option = document.createElement('option');
    option.value = 'p1';
    option.textContent = 'Synthetic cross-team player';
    select.appendChild(option);
  });
  await rows.nth(1).locator('[data-player]').selectOption('p1');
  await fillSingleHalf(page, [40000, 30000, 20000, 10000]);
  await rows.nth(0).locator('[data-player]').selectOption('p1');
  await rows.nth(1).locator('[data-player]').selectOption('p1');

  await page.locator('#save-result').click();
  await expect(page.locator('#admin-status')).toContainText('选手 Player 1 重复');
  expect(await page.evaluate(() => SPL.results.length)).toBe(0);
  expect(await page.evaluate(() => localStorage.getItem('spl-league-draft-v3'))).toBeNull();
  await context.close();
});

test('player assigned to the wrong team is rejected', async ({ browser }) => {
  const context = await browser.newContext();
  const page = await context.newPage();
  await openAdmin(page, { fixture: true });
  await fillSingleHalf(page, [40000, 30000, 20000, 10000]);
  await page.locator('.entry-row').first().locator('[data-player]').evaluate(select => {
    const option = document.createElement('option');
    option.value = 'p2';
    option.textContent = 'Synthetic cross-team player';
    select.appendChild(option);
  });
  await page.locator('.entry-row').first().locator('[data-player]').selectOption('p2');

  await page.locator('#save-result').click();
  await expect(page.locator('#admin-status')).toContainText('Player 2 不属于 Team 1');
  expect(await page.evaluate(() => SPL.results.length)).toBe(0);
  expect(await page.evaluate(() => localStorage.getItem('spl-league-draft-v3'))).toBeNull();
  expect(await page.locator('[data-score]').evaluateAll(inputs => inputs.map(input => input.value)))
    .toEqual(['40000', '30000', '20000', '10000']);
  await context.close();
});

test('valid record saves normally and preserves existing PT calculations', async ({ browser }) => {
  const context = await browser.newContext();
  const page = await context.newPage();
  await openAdmin(page, { fixture: true });
  await fillSingleHalf(page, [40000, 30000, 20000, 10000]);

  expect(await page.locator('[data-pt]').evaluateAll(cells => cells.map(cell => cell.textContent.trim())))
    .toEqual(['+60', '+10', '-20', '-50']);
  await page.locator('#save-result').click();
  await expect(page.locator('#admin-status')).toContainText('已保存 Test Day · TABLE 1');
  const saved = await page.evaluate(() => ({
    resultCount: SPL.results.length,
    scores: SPL.results[0].halves[0].seats.map(seat => seat.score),
    pts: SPL.halfPts(SPL.results[0].halves[0]).map(row => row.pt),
    draft: JSON.parse(localStorage.getItem('spl-league-draft-v3'))
  }));
  expect(saved.resultCount).toBe(1);
  expect(saved.scores).toEqual([40000, 30000, 20000, 10000]);
  expect(saved.pts).toEqual([60, 10, -20, -50]);
  expect(saved.draft.data.results).toHaveLength(1);
  await context.close();
});

test('storage failure keeps raw form inputs available in the current page', async ({ browser }) => {
  const context = await browser.newContext();
  const page = await context.newPage();
  await openAdmin(page, { fixture: true });
  await page.evaluate(() => {
    const original = Storage.prototype.setItem;
    Storage.prototype.setItem = function (key, value) {
      if (key === 'spl-league-draft-v3') throw new DOMException('quota exceeded', 'QuotaExceededError');
      return original.call(this, key, value);
    };
  });
  await fillSingleHalf(page, ['400', '300', '200', '100']);
  await page.locator('#save-result').click();
  await expect(page.locator('#admin-status')).toContainText('写入失败');
  expect(await page.locator('[data-score]').evaluateAll(inputs => inputs.map(input => input.value)))
    .toEqual(['400', '300', '200', '100']);
  expect(await page.evaluate(() => SPL.results.length)).toBe(0);
  await context.close();
});

test('two tables keep independent inputs and saving one leaves the other untouched', async ({ browser }) => {
  const context = await browser.newContext();
  const page = await context.newPage();
  await openAdmin(page, { fixture: true, data: multiTableLeagueData() });
  await fillSingleHalf(page, [40000, 30000, 20000, 10000]);
  await page.locator('#table-select').selectOption('2');
  await fillSingleHalf(page, [10000, 20000, 30000, 40000]);

  await page.locator('#table-select').selectOption('1');
  expect(await page.locator('[data-score]').evaluateAll(inputs => inputs.map(input => input.value)))
    .toEqual(['40000', '30000', '20000', '10000']);
  await page.locator('#table-select').selectOption('2');
  expect(await page.locator('[data-score]').evaluateAll(inputs => inputs.map(input => input.value)))
    .toEqual(['10000', '20000', '30000', '40000']);

  await page.locator('#save-result').click();
  await expect(page.locator('#admin-status')).toContainText('已保存 Test Day · TABLE 2');
  await page.locator('#table-select').selectOption('1');
  expect(await page.locator('[data-score]').evaluateAll(inputs => inputs.map(input => input.value)))
    .toEqual(['40000', '30000', '20000', '10000']);
  await context.close();
});

test('successful save commits the current table and keeps the other table dirty input', async ({ browser }) => {
  const context = await browser.newContext();
  const page = await context.newPage();
  await openAdmin(page, { fixture: true, data: multiTableLeagueData() });
  await fillSingleHalf(page, ['400', '300', '200', '100']);
  await page.locator('#table-select').selectOption('2');
  await fillSingleHalf(page, ['100', '200', '300', '400']);

  await page.locator('#table-select').selectOption('1');
  await page.locator('#save-result').click();
  await expect(page.locator('#admin-status')).toContainText('已保存 Test Day · TABLE 1');
  expect(await page.locator('[data-score]').evaluateAll(inputs => inputs.map(input => input.value)))
    .toEqual(['40000', '30000', '20000', '10000']);
  expect(await page.evaluate(() => SPL.results[0].halves[0].seats.map(seat => seat.score)))
    .toEqual([40000, 30000, 20000, 10000]);

  await page.locator('#table-select').selectOption('2');
  expect(await page.locator('[data-score]').evaluateAll(inputs => inputs.map(input => input.value)))
    .toEqual(['100', '200', '300', '400']);
  await expect(page.locator('#save-state')).toHaveText('有未保存修改');
  await context.close();
});

test('a pristine rendered form cannot override a newly loaded draft', async ({ browser }) => {
  const context = await browser.newContext();
  const page = await context.newPage();
  await openAdmin(page, { fixture: true });
  const latest = leagueData();
  latest.results = [tableResult('test-day', 1, [10000, 20000, 30000, 40000])];
  const serialized = draftRecord(latest, null, 'latest-pristine-revision');
  await page.evaluate(({ key, value }) => {
    localStorage.setItem(key, value);
    window.dispatchEvent(new CustomEvent('spl-draft-updated', {
      detail: { workspace: 'season', revision: 'latest-pristine-revision' }
    }));
  }, { key: draftKey, value: serialized });

  await expect(page.locator('#load-latest-draft')).toBeVisible();
  await page.locator('#load-latest-draft').click();
  expect(await page.locator('[data-score]').evaluateAll(inputs => inputs.map(input => input.value)))
    .toEqual(['10000', '20000', '30000', '40000']);
  expect(await page.evaluate(() => SPL.results[0].halves[0].seats.map(seat => seat.score)))
    .toEqual([10000, 20000, 30000, 40000]);
  await context.close();
});

test('loading latest is blocked while edited form data is dirty and preserves it', async ({ browser }) => {
  const context = await browser.newContext();
  const page = await context.newPage();
  await openAdmin(page, { fixture: true });
  await page.locator('[data-score]').first().fill('39000');
  const latest = leagueData();
  latest.results = [tableResult('test-day', 1, [10000, 20000, 30000, 40000])];
  const serialized = draftRecord(latest, null, 'latest-after-edit-revision');
  await page.evaluate(({ key, value }) => {
    localStorage.setItem(key, value);
    window.dispatchEvent(new CustomEvent('spl-draft-updated', {
      detail: { workspace: 'season', revision: 'latest-after-edit-revision' }
    }));
    document.getElementById('load-latest-draft').click();
  }, { key: draftKey, value: serialized });

  await expect(page.locator('#admin-status')).toContainText('本页有未保存编辑');
  expect(await page.locator('[data-score]').first().inputValue()).toBe('39000');
  expect(await page.evaluate(() => SPL.results.length)).toBe(0);
  expect(await page.evaluate(key => localStorage.getItem(key), draftKey)).toBe(serialized);
  await context.close();
});

test('importing changed results invalidates only affected table snapshots', async ({ browser }) => {
  const context = await browser.newContext();
  const page = await context.newPage();
  await openAdmin(page, { fixture: true, data: multiTableLeagueData() });
  await fillSingleHalf(page, [40000, 30000, 20000, 10000]);
  await page.locator('#table-select').selectOption('2');
  await fillSingleHalf(page, [10000, 20000, 30000, 40000]);
  await page.locator('#table-select').selectOption('1');

  const imported = multiTableLeagueData();
  imported.results = [tableResult('test-day', 1, [15000, 25000, 30000, 30000])];
  page.once('dialog', dialog => dialog.accept());
  await page.locator('#import-file').setInputFiles({
    name: 'synthetic-new-data.json',
    mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify(imported))
  });
  await expect(page.locator('#admin-status')).toContainText('已导入 synthetic-new-data.json');
  expect(await page.locator('[data-score]').evaluateAll(inputs => inputs.map(input => input.value)))
    .toEqual(['15000', '25000', '30000', '30000']);

  await page.locator('#table-select').selectOption('2');
  expect(await page.locator('[data-score]').evaluateAll(inputs => inputs.map(input => input.value)))
    .toEqual(['10000', '20000', '30000', '40000']);
  await context.close();
});

test('import preview cancellation preserves current data and dirty record input', async ({ browser }) => {
  const context = await browser.newContext();
  const page = await context.newPage();
  await openAdmin(page, { fixture: true });
  await page.locator('[data-score]').first().fill('12345');
  const before = await page.evaluate(() => JSON.stringify({
    data: SPL.cleanData(),
    results: SPL.results,
    origin: SPL.dataOrigin
  }));
  const imported = leagueData({ meta: { notes: 'must-not-apply' } });
  let previewMessage = '';
  page.once('dialog', async dialog => {
    previewMessage = dialog.message();
    await dialog.dismiss();
  });
  await page.locator('#import-file').setInputFiles({
    name: 'cancelled-synthetic.json',
    mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify(imported))
  });

  await expect.poll(() => previewMessage).toContain('导入预检通过');
  await expect(page.locator('#admin-status')).toContainText('导入已取消');
  expect(await page.evaluate(() => JSON.stringify({
    data: SPL.cleanData(),
    results: SPL.results,
    origin: SPL.dataOrigin
  }))).toBe(before);
  expect(await page.locator('[data-score]').first().inputValue()).toBe('12345');
  await expect(page.locator('#save-state')).toHaveText('有未保存修改');
  await context.close();
});

test('import preflight rejects duplicate keys, invalid references, and forged runtime maps', async ({ browser }) => {
  const context = await browser.newContext();
  const page = await context.newPage();
  await openAdmin(page, { fixture: true });
  await page.locator('[data-score]').first().fill('23456');
  const before = await page.evaluate(() => JSON.stringify({
    data: SPL.cleanData(),
    origin: SPL.dataOrigin,
    base: SPL.baseReleaseId
  }));
  const duplicateDay = leagueData();
  duplicateDay.schedule.push({ ...duplicateDay.schedule[0] });
  const duplicateTable = leagueData();
  duplicateTable.schedule[0].tables.push({ ...duplicateTable.schedule[0].tables[0] });
  const duplicateResult = leagueData();
  duplicateResult.results = [
    tableResult('test-day', 1, [40000, 30000, 20000, 10000]),
    tableResult('test-day', 1, [25000, 25000, 25000, 25000])
  ];
  const invalidPlayer = leagueData();
  invalidPlayer.results = [tableResult('test-day', 1, [40000, 30000, 20000, 10000])];
  invalidPlayer.results[0].halves[0].seats[0].playerId = 'missing-player';
  const duplicatePlayer = leagueData();
  duplicatePlayer.teams[1].players[0].id = 'p1';
  const wrongPlayerOwner = leagueData();
  wrongPlayerOwner.results = [tableResult('test-day', 1, [40000, 30000, 20000, 10000])];
  wrongPlayerOwner.results[0].halves[0].seats[0].playerId = 'p2';
  const invalidTotal = leagueData();
  invalidTotal.results = [tableResult('test-day', 1, [40000, 30000, 20000, 9000])];
  const forgedMap = leagueData();
  forgedMap.teamMap = { fake: { id: 'fake', players: [] } };
  forgedMap.teams = { fake: { id: 'fake', players: [] } };

  const errors = await page.evaluate(inputs => inputs.map(input => {
    try {
      SPL.prepareImport(input.data);
      return '';
    } catch (error) {
      return error.message;
    }
  }), [
    { data: duplicateDay },
    { data: duplicateTable },
    { data: duplicateResult },
    { data: invalidPlayer },
    { data: duplicatePlayer },
    { data: wrongPlayerOwner },
    { data: invalidTotal },
    { data: forgedMap }
  ]);
  expect(errors[0]).toContain('比赛日 id 重复');
  expect(errors[1]).toContain('桌号重复');
  expect(errors[2]).toContain('重复赛果');
  expect(errors[3]).toContain('无效选手');
  expect(errors[4]).toContain('选手 id 重复');
  expect(errors[5]).toContain('不属于队伍');
  expect(errors[6]).toContain('必须为 100,000');
  expect(errors[7]).toContain('teams 必须是非空数组');
  expect(await page.evaluate(() => JSON.stringify({
    data: SPL.cleanData(),
    origin: SPL.dataOrigin,
    base: SPL.baseReleaseId
  }))).toBe(before);
  expect(await page.locator('[data-score]').first().inputValue()).toBe('23456');
  await context.close();
});

test('import preflight rejects dynamic advancement results without explicit teams', async ({ browser }) => {
  const context = await browser.newContext();
  const page = await context.newPage();
  await openAdmin(page, { fixture: true });

  const outcomes = await page.evaluate(() => {
    const makeData = (stage, scheduledTeams, resultTeams) => {
      const data = {
        meta: { advanceFromRegular: 4, advanceFromSemifinal: 4 },
        teams: ['t1', 't2', 't3', 't4', 't5'].map((id, index) => ({
          id,
          name: id,
          players: [{ id: `p${index + 1}`, name: `Player ${index + 1}` }]
        })),
        schedule: [{
          id: 'test-day',
          no: 1,
          stage,
          tables: [{ no: 1, teams: scheduledTeams }]
        }],
        results: [{
          id: 'test-result',
          dayId: 'test-day',
          stage,
          table: 1,
          halves: [{
            seats: resultTeams.map((teamId, index) => ({
              teamId,
              playerId: `p${index + 1}`,
              score: [40000, 30000, 20000, 10000][index]
            }))
          }]
        }],
        penalties: []
      };
      try {
        SPL.prepareImport(data);
        return 'accepted';
      } catch (error) {
        return error.message;
      }
    };

    return {
      dynamicSemifinal: makeData('semifinal', [], ['t1', 't2', 't3', 't4']),
      dynamicFinal: makeData('final', [], ['t1', 't2', 't3', 't4']),
      explicitMismatch: makeData('semifinal', ['t1', 't2', 't3', 't5'], ['t1', 't2', 't3', 't4']),
      explicitMatch: makeData('semifinal', ['t1', 't2', 't3', 't4'], ['t1', 't2', 't3', 't4'])
    };
  });

  expect(outcomes.dynamicSemifinal).toContain('无法可靠验证晋级资格');
  expect(outcomes.dynamicFinal).toContain('无法可靠验证晋级资格');
  expect(outcomes.explicitMismatch).toContain('赛程桌次阵容不一致');
  expect(outcomes.explicitMatch).toBe('accepted');
  await context.close();
});

test('conflict-copy readback uncertainty is explicit and does not retry or replace data', async ({ browser }) => {
  const context = await browser.newContext();
  const page = await context.newPage();
  await openAdmin(page, { fixture: true });
  await page.locator('[data-score]').first().fill('34567');

  const externalRecord = draftRecord(leagueData({ meta: { notes: 'external-revision' } }), null, 'external-revision');
  await page.evaluate(({ draftKey, externalRecord }) => {
    localStorage.setItem(draftKey, externalRecord);
    const nativeGet = Storage.prototype.getItem;
    const nativeSet = Storage.prototype.setItem;
    const prefix = 'spl-league-conflict-v3:season:';
    let conflictKey = null;
    window.conflictCopyWrites = 0;
    window.readConflictCopy = () => conflictKey ? nativeGet.call(localStorage, conflictKey) : null;
    Storage.prototype.setItem = function (key, value) {
      if (key.indexOf(prefix) === 0) {
        conflictKey = key;
        window.conflictCopyWrites += 1;
      }
      return nativeSet.call(this, key, value);
    };
    Storage.prototype.getItem = function (key) {
      if (key === conflictKey && nativeGet.call(this, key) !== null) return 'readback-mismatch';
      return nativeGet.call(this, key);
    };
  }, { draftKey, externalRecord });

  const before = await page.evaluate(() => JSON.stringify({
    data: SPL.cleanData(),
    origin: SPL.dataOrigin
  }));
  page.once('dialog', dialog => dialog.accept());
  await page.locator('#import-file').setInputFiles({
    name: 'conflict-copy-uncertain.json',
    mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify(leagueData({ meta: { notes: 'conflict-candidate' } })))
  });

  await expect(page.locator('#admin-status')).toContainText(
    '冲突副本保存结果无法确认，副本可能已经写入，请勿重复操作；请先检查草稿状态。'
  );
  await expect(page.locator('#admin-status')).not.toContainText('草稿保存失败');
  await expect(page.locator('#admin-status')).not.toContainText('已导入');
  expect(await page.evaluate(() => window.conflictCopyWrites)).toBe(1);
  expect(await page.evaluate(key => localStorage.getItem(key), draftKey)).toBe(externalRecord);
  expect(await page.evaluate(() => JSON.stringify({
    data: SPL.cleanData(),
    origin: SPL.dataOrigin
  }))).toBe(before);
  expect(await page.locator('[data-score]').first().inputValue()).toBe('34567');
  const conflictCopy = await page.evaluate(() => JSON.parse(window.readConflictCopy()));
  expect(conflictCopy.data.meta.notes).toBe('conflict-candidate');
  await context.close();
});

test('uncertain import draft write does not apply data or retry automatically', async ({ browser }) => {
  const context = await browser.newContext();
  const page = await context.newPage();
  await openAdmin(page, { fixture: true });
  await page.locator('[data-score]').first().fill('34567');
  const before = await page.evaluate(() => JSON.stringify({
    data: SPL.cleanData(),
    origin: SPL.dataOrigin
  }));
  await page.evaluate(key => {
    const nativeGet = Storage.prototype.getItem;
    const nativeSet = Storage.prototype.setItem;
    window.importDraftWrites = 0;
    let written = false;
    Storage.prototype.setItem = function (storageKey, value) {
      if (storageKey === key) {
        window.importDraftWrites += 1;
        written = true;
      }
      return nativeSet.call(this, storageKey, value);
    };
    Storage.prototype.getItem = function (storageKey) {
      if (storageKey === key && written) throw new DOMException('readback denied', 'SecurityError');
      return nativeGet.call(this, storageKey);
    };
    window.readUncertainDraft = () => nativeGet.call(localStorage, key);
  }, draftKey);

  page.once('dialog', dialog => dialog.accept());
  await page.locator('#import-file').setInputFiles({
    name: 'uncertain-synthetic.json',
    mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify(leagueData({ meta: { notes: 'uncertain-import' } })))
  });
  await expect(page.locator('#admin-status')).toContainText('导入保存结果无法确认');
  expect(await page.evaluate(() => JSON.stringify({
    data: SPL.cleanData(),
    origin: SPL.dataOrigin
  }))).toBe(before);
  expect(await page.locator('[data-score]').first().inputValue()).toBe('34567');
  expect(await page.evaluate(() => window.importDraftWrites)).toBe(1);
  expect(await page.evaluate(() => {
    const record = JSON.parse(window.readUncertainDraft());
    return { baseReleaseId: record.baseReleaseId, notes: record.data.meta.notes };
  })).toEqual({ baseReleaseId: null, notes: 'uncertain-import' });
  await context.close();
});

test('import storage failure leaves current data and dirty input unchanged', async ({ browser }) => {
  const context = await browser.newContext();
  const page = await context.newPage();
  await openAdmin(page, { fixture: true });
  await page.locator('[data-score]').first().fill('45678');
  const before = await page.evaluate(() => JSON.stringify({
    data: SPL.cleanData(),
    origin: SPL.dataOrigin
  }));
  await page.evaluate(() => {
    const nativeSet = Storage.prototype.setItem;
    Storage.prototype.setItem = function (key, value) {
      if (key === 'spl-league-draft-v3') throw new DOMException('quota exceeded', 'QuotaExceededError');
      return nativeSet.call(this, key, value);
    };
  });
  page.once('dialog', dialog => dialog.accept());
  await page.locator('#import-file').setInputFiles({
    name: 'storage-failure-synthetic.json',
    mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify(leagueData({ meta: { notes: 'must-not-apply' } })))
  });

  await expect(page.locator('#admin-status')).toContainText('导入未应用：草稿保存失败');
  expect(await page.evaluate(() => JSON.stringify({
    data: SPL.cleanData(),
    origin: SPL.dataOrigin
  }))).toBe(before);
  expect(await page.locator('[data-score]').first().inputValue()).toBe('45678');
  await expect(page.locator('#save-state')).toHaveText('有未保存修改');
  await context.close();
});

test('failed draft persistence leaves existing results unchanged and retains raw input', async ({ browser }) => {
  const context = await browser.newContext();
  const page = await context.newPage();
  const initial = leagueData();
  initial.results = [tableResult('test-day', 1, [25000, 25000, 25000, 25000])];
  await openAdmin(page, { fixture: true, data: initial });
  const before = await page.evaluate(() => JSON.stringify(SPL.results));
  await page.evaluate(() => {
    const original = Storage.prototype.setItem;
    Storage.prototype.setItem = function (key, value) {
      if (key === 'spl-league-draft-v3') throw new DOMException('quota exceeded', 'QuotaExceededError');
      return original.call(this, key, value);
    };
  });
  await fillSingleHalf(page, ['400', '300', '200', '100']);
  await page.locator('#save-result').click();

  await expect(page.locator('#admin-status')).toContainText('写入失败');
  await expect(page.locator('#admin-status')).not.toContainText('正在发布');
  expect(await page.evaluate(() => JSON.stringify(SPL.results))).toBe(before);
  expect(await page.locator('[data-score]').evaluateAll(inputs => inputs.map(input => input.value)))
    .toEqual(['400', '300', '200', '100']);
  expect(await page.evaluate(() => localStorage.getItem('spl-league-draft-v3'))).toBeNull();
  await context.close();
});

test('validation and draft persistence failures never publish through save-and-publish', async ({ browser }) => {
  for (const failure of ['validation', 'storage']) {
    const context = await browser.newContext();
    const apiCalls = await blockGitHubRequests(context);
    const data = leagueData({ meta: { draft: false, placeholder: false } });
    const page = await context.newPage();
    await openAdmin(page, { fixture: true, data, approvedBase: approvedBaseId(data) });
    await page.locator('#gh-token').fill('synthetic-test-value');
    await fillSingleHalf(page, failure === 'validation'
      ? [40000, 30000, 20000, 9000]
      : [40000, 30000, 20000, 10000]);
    if (failure === 'storage') {
      await page.evaluate(() => {
        const original = Storage.prototype.setItem;
        Storage.prototype.setItem = function (key, value) {
          if (key === 'spl-league-draft-v3') throw new DOMException('quota exceeded', 'QuotaExceededError');
          return original.call(this, key, value);
        };
      });
    }

    await page.locator('#save-publish').click();
    await expect(page.locator('#admin-status')).toContainText(
      failure === 'validation' ? '必须为 100,000' : '写入失败'
    );
    expect(apiCalls()).toBe(0);
    expect(await page.evaluate(() => SPL.results.length)).toBe(0);
    await context.close();
  }
});

test('publish-site save failure sends no GitHub request and preserves results and inputs', async ({ browser }) => {
  const context = await browser.newContext();
  const apiCalls = await blockGitHubRequests(context);
  const data = leagueData({ meta: { draft: false, placeholder: false } });
  const page = await context.newPage();
  await openAdmin(page, { fixture: true, data, approvedBase: approvedBaseId(data) });
  await page.locator('#gh-token').fill('synthetic-test-value');
  await fillSingleHalf(page, ['400', '300', '200', '100']);
  const resultsBefore = await page.evaluate(() => JSON.stringify(SPL.results));
  await page.evaluate(() => {
    const original = Storage.prototype.setItem;
    Storage.prototype.setItem = function (key, value) {
      if (key === 'spl-league-draft-v3') throw new DOMException('quota exceeded', 'QuotaExceededError');
      return original.call(this, key, value);
    };
  });

  await page.locator('#publish-site').click();
  await expect(page.locator('#admin-status')).toContainText('写入失败');
  await expect(page.locator('#save-state')).toHaveText('有未保存修改');
  expect(apiCalls()).toBe(0);
  expect(await page.evaluate(() => JSON.stringify(SPL.results))).toBe(resultsBefore);
  expect(await page.locator('[data-score]').evaluateAll(inputs => inputs.map(input => input.value)))
    .toEqual(['400', '300', '200', '100']);
  expect(await page.evaluate(() => localStorage.getItem('spl-league-draft-v3'))).toBeNull();
  await context.close();
});

function directorFixtureState() {
  const seats = ['东', '南', '西', '北'];
  return {
    event: 'Synthetic event',
    date: '2026.12.19',
    stage: 'TEST',
    match: 'Match 1',
    round: '东 1 局',
    table: 'TABLE 01',
    time: '19:30',
    players: seats.map((seat, index) => ({
      seat,
      team: `Team ${index + 1}`,
      name: `Player ${index + 1}`,
      score: (index + 1) * 1000,
      avatar: '',
      tenpai: false,
      wait: ''
    })),
    ocr_boxes: seats.map((_seat, index) => ({
      x: index * 10,
      y: 0,
      w: 10,
      h: 10,
      rotate: 0
    }))
  };
}

async function openDirectorWithOcr(page, scores, onStatePost) {
  const statePosts = [];
  await page.route('**/director.html', async route => {
    const response = await route.fetch();
    const html = await response.text();
    await route.fulfill({
      response,
      body: html.replace(
        '</head>',
        '<meta name="director-local-mode" content="1">' +
        '<meta name="director-api-token" content="synthetic-test-token"></head>'
      )
    });
  });
  await page.route('**/api/capture', route => route.fulfill({
    json: {
      ok: true,
      capture: {
        mode: 'desktop',
        state: 'desktop',
        paused: false,
        code: null,
        reason: null,
        window: null,
        roi: null,
        sequence: null
      }
    }
  }));
  await page.route('**/api/state', async route => {
    if (route.request().method() === 'GET') {
      await route.fulfill({ json: Object.assign(directorFixtureState(), { capture: { mode: 'desktop' } }) });
      return;
    }
    const state = JSON.parse(route.request().postData());
    statePosts.push(state);
    if (onStatePost) {
      await onStatePost(route, state);
      return;
    }
    await route.fulfill({ json: { ok: true, state } });
  });
  await page.route('**/api/ocr', route => route.fulfill({
    json: {
      ok: true,
      scores,
      texts: scores.map(score => score == null ? '' : String(score)),
      width: 1920,
      height: 1080
    }
  }));
  await page.goto('/director.html');
  await expect(page.locator('#status')).toContainText('已连接导播服务');
  return statePosts;
}

test('director OCR preserves failed values and blocks sync when a failed seat is blank', async ({ page }) => {
  const statePosts = await openDirectorWithOcr(page, [null, 26000, null, 30000]);
  const scoreInputs = page.locator('.pcard [data-f="score"]');
  await scoreInputs.nth(0).fill('');

  await page.locator('#ocr').click();

  await expect(scoreInputs.nth(0)).toHaveValue('');
  await expect(scoreInputs.nth(1)).toHaveValue('26000');
  await expect(scoreInputs.nth(2)).toHaveValue('3000');
  await expect(page.locator('#status')).toContainText('东');
  await expect(page.locator('#status')).toContainText('东、西');
  await expect(page.locator('#status')).toContainText('未同步');
  expect(statePosts).toHaveLength(0);
});

test('director OCR sync preserves failed scores and accepts negative and zero values', async ({ page }) => {
  const statePosts = await openDirectorWithOcr(page, [null, -1200, 0, 30000]);

  await page.locator('#ocr').click();

  await expect(page.locator('#status')).toContainText('已同步到直播画面');
  expect(statePosts).toHaveLength(1);
  expect(statePosts[0].players.map(player => player.score))
    .toEqual([1000, -1200, 0, 30000]);
});

test('older state sync response cannot overwrite newer OCR scores', async ({ page }) => {
  let releaseFirstSync;
  let markFirstSyncStarted;
  let markFirstSyncFinished;
  const firstSyncGate = new Promise(resolve => { releaseFirstSync = resolve; });
  const firstSyncStarted = new Promise(resolve => { markFirstSyncStarted = resolve; });
  const firstSyncFinished = new Promise(resolve => { markFirstSyncFinished = resolve; });
  let postCount = 0;
  let firstSyncState;
  const statePosts = await openDirectorWithOcr(
    page,
    [38300, -4300, 23800, -23800],
    async (route, state) => {
      postCount++;
      if (postCount === 1) {
        firstSyncState = state;
        markFirstSyncStarted();
        await firstSyncGate;
        await route.fulfill({ json: { ok: true, state: firstSyncState } });
        markFirstSyncFinished();
        return;
      }
      await route.fulfill({ json: { ok: true, state } });
    }
  );
  const scoreInputs = page.locator('.pcard [data-f="score"]');

  await expect.poll(() => scoreInputs.evaluateAll(inputs => inputs.map(input => input.value)))
    .toEqual(['1000', '2000', '3000', '4000']);

  await page.locator('#sync').click();
  await firstSyncStarted;
  await page.locator('#ocr').click();
  await expect(page.locator('#status')).toContainText('已同步到直播画面');
  await expect.poll(() => scoreInputs.evaluateAll(inputs => inputs.map(input => input.value)))
    .toEqual(['38300', '-4300', '23800', '-23800']);

  releaseFirstSync();
  await firstSyncFinished;
  await expect.poll(() => scoreInputs.evaluateAll(inputs => inputs.map(input => input.value)))
    .toEqual(['38300', '-4300', '23800', '-23800']);
  expect(statePosts).toHaveLength(2);
});

test('older state sync response cannot overwrite newer manual input', async ({ page }) => {
  let releaseSync;
  let markSyncStarted;
  let markSyncFinished;
  const syncGate = new Promise(resolve => { releaseSync = resolve; });
  const syncStarted = new Promise(resolve => { markSyncStarted = resolve; });
  const syncFinished = new Promise(resolve => { markSyncFinished = resolve; });
  const statePosts = await openDirectorWithOcr(page, [null, null, null, null], async (route, state) => {
    markSyncStarted();
    await syncGate;
    await route.fulfill({ json: { ok: true, state } });
    markSyncFinished();
  });
  const scoreInputs = page.locator('.pcard [data-f="score"]');

  await page.locator('#sync').click();
  await syncStarted;
  await scoreInputs.nth(1).fill('9876');
  releaseSync();
  await syncFinished;

  await expect.poll(() => scoreInputs.evaluateAll(inputs => inputs.map(input => input.value)))
    .toEqual(['1000', '9876', '3000', '4000']);
  expect(statePosts).toHaveLength(1);
});

test('failed state sync keeps the current form values', async ({ page }) => {
  const statePosts = await openDirectorWithOcr(page, [null, null, null, null], async route => {
    await route.fulfill({
      status: 500,
      contentType: 'application/json',
      body: JSON.stringify({ ok: false, error: 'synthetic sync failure' })
    });
  });
  const scoreInputs = page.locator('.pcard [data-f="score"]');
  await scoreInputs.nth(1).fill('-8765');

  await page.locator('#sync').click();

  await expect(page.locator('#status')).toContainText('同步失败');
  await expect.poll(() => scoreInputs.evaluateAll(inputs => inputs.map(input => input.value)))
    .toEqual(['1000', '-8765', '3000', '4000']);
  expect(statePosts).toHaveLength(1);
});

test('manual director sync still submits manually entered negative scores', async ({ page }) => {
  const statePosts = await openDirectorWithOcr(page, [null, null, null, null]);
  await page.locator('.pcard [data-f="score"]').nth(0).fill('-100');

  await page.locator('#sync').click();

  await expect(page.locator('#status')).toContainText('已同步到直播画面');
  expect(statePosts).toHaveLength(1);
  expect(statePosts[0].players[0].score).toBe(-100);
});

import { test, expect } from '@playwright/test';

test('create, reload and select a persisted project', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByText('No projects yet. Create your first project to begin.')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Create project', exact: true })).toBeDisabled();
  await page.getByLabel('Project name', { exact: true }).fill('Customer API migration');
  await page.getByLabel('Description').fill('<script>alert("synthetic")</script>');
  await page.getByRole('button', { name: 'Create project', exact: true }).click();
  await expect(page.getByText('Created Customer API migration. Your project is saved.')).toBeVisible();
  await page.reload();
  await page.getByRole('button', { name: /Customer API migration/ }).click();
  await expect(page.getByRole('heading', { name: 'Customer API migration' })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Customer API migration' })).toContainText('<script>alert("synthetic")</script>');
  await expect(page.locator('script:not([src])')).toHaveCount(0);
  await page.screenshot({ path: 'test-results/project-workspace.png', fullPage: true });
});

test('load failure can be retried and failed saves preserve input', async ({ page }) => {
  await page.route('**/api/projects?*', route => route.fulfill({ status: 503, body: '{}' }));
  await page.goto('/');
  await expect(page.getByRole('alert')).toContainText('Projects could not be loaded');
  await page.unroute('**/api/projects?*');
  await page.getByRole('button', { name: 'Retry', exact: true }).click();
  await expect(page.getByRole('alert')).toHaveCount(0);
  await expect(page.getByRole('region', { name: 'Your projects' })).toHaveAttribute('aria-busy', 'false');
  await page.route('**/api/projects', route => route.fulfill({ status: 503, body: '{}' }));
  await page.getByLabel('Project name', { exact: true }).fill('Retain my draft');
  await page.getByRole('button', { name: 'Create project', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('Project could not be saved');
  await expect(page.getByLabel('Project name', { exact: true })).toHaveValue('Retain my draft');
});

test('upload JSON and YAML, reject duplicates, reload and choose project-scoped versions', async ({ page }) => {
  test.setTimeout(90_000);
  await page.goto('/');
  await page.getByLabel('Project name', { exact: true }).fill('Upload walkthrough');
  await page.getByRole('button', { name: 'Create project', exact: true }).click();
  await page.getByRole('button', { name: 'Manage contracts' }).click();
  await expect(page.getByText('No contracts yet')).toBeVisible();
  for (const [version, file] of [['v1', 'customer-v1.json'], ['v2', 'customer-v2.yaml']]) {
    await page.getByLabel('Version label', { exact: true }).fill(version);
    await page.getByLabel('OpenAPI file').setInputFiles(`../docs/examples/${file}`);
    await page.getByRole('button', { name: 'Upload contract', exact: true }).click();
    await expect(page.getByText(`Saved ${version}. This contract version is immutable.`)).toBeVisible({ timeout: 15_000 });
  }
  await page.getByLabel('Version label', { exact: true }).fill('v1');
  await page.getByLabel('OpenAPI file').setInputFiles('../docs/examples/customer-v1.json');
  await page.getByRole('button', { name: 'Upload contract', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('already exists', { timeout: 15_000 });
  await page.getByLabel('Version label', { exact: true }).fill('bad');
  await page.getByLabel('OpenAPI file').setInputFiles({ name: 'invalid.json', mimeType: 'application/json', buffer: Buffer.from('{}') });
  await page.getByRole('button', { name: 'Upload contract', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('Validation failed', { timeout: 15_000 });
  await page.reload();
  await page.getByRole('button', { name: /Upload walkthrough/ }).click();
  await page.getByRole('button', { name: 'Manage contracts' }).click();
  await expect(page.getByRole('region', { name: 'Saved versions' }).getByRole('listitem')).toHaveCount(2);
  await page.getByLabel('Baseline version').selectOption({ label: 'v1 · customer-v1.json' });
  await page.getByLabel('Candidate version').selectOption({ label: 'v1 · customer-v1.json' });
  await expect(page.getByText('Choose two different versions.')).toBeVisible();
  await page.getByLabel('Candidate version').selectOption({ label: 'v2 · customer-v2.yaml' });
  await expect(page.getByText('v1 → v2 · Version pair ready.')).toBeVisible();
  await page.getByRole('button', { name: 'Compare contracts', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Contract changes' })).toBeVisible();
  await page.getByLabel('Filter by severity').selectOption('breaking');
  await page.locator('.change-option').first().click();
  await expect(page.getByText('Rule:', { exact: false })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Analyze impact', exact: true })).toBeDisabled();
  await page.getByLabel('Exact code search term').fill('full_name');
  await page.getByLabel('Documentation search terms').fill('customer');
  const projectRows = await (await page.request.get('/api/projects?limit=100')).json();
  const reportProject = projectRows.find((item: { name: string }) => item.name === 'Upload walkthrough');
  const docUpload = await page.request.post(`/api/projects/${reportProject.id}/documents?provider=demo&api_version=v2&document_type=migration&source_ref=migration.md`, { headers: { 'Content-Type': 'text/plain' }, data: 'customer migration: replace full_name with display_name.' });
  expect(docUpload.status()).toBe(201);
  const selectedChange = await page.getByText('Stable change ID:', { exact: false }).textContent();
  const analysisResponse = page.waitForResponse(response => response.url().endsWith('/analyses') && response.request().method() === 'POST');
  await page.getByRole('button', { name: 'Analyze impact', exact: true }).click();
  const createdAnalysis = await analysisResponse;
  expect(createdAnalysis.status()).toBe(201);
  const savedAnalysis = await createdAnalysis.json();
  expect(selectedChange).toContain(savedAnalysis.change_id);
  expect(savedAnalysis.change_id).toBe(savedAnalysis.report.change.id);
  expect(savedAnalysis.report.model_status).toBe('offline');
  await expect(page.getByText('Analysis saved.', { exact: true })).toBeVisible();
  await expect(page.getByText('Saved with evidence gaps')).toBeVisible();
  await page.getByRole('button', { name: 'Check saved analyses' }).click();
  await page.getByRole('button', { name: /Open saved run/ }).first().click();
  await expect(page.getByText(savedAnalysis.id, { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'View impact report', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Impact summary' })).toBeVisible();
  await expect(page.getByText('Partial evidence', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Source 1: Contract' }).click();
  await expect(page.getByRole('article', { name: 'Source 1: Contract' })).toBeFocused();
  await expect(page.getByRole('heading', { name: 'Source 2: migration.md' })).toBeVisible();
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 1000 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
    await page.screenshot({ path: `test-results/impact-report-live-${width}.png`, fullPage: true });
  }
  await page.getByRole('button', { name: 'Open migration workflow' }).click();
  await page.getByRole('button', { name: 'Start review session' }).click();
  await expect(page.getByRole('heading', { name: 'Conversation', exact: true })).toBeVisible();
  await page.getByLabel('Message', { exact: true }).fill('<img src=x onerror=alert(1)>');
  await page.getByRole('button', { name: 'Save message' }).click();
  await expect(page.getByRole('region', { name: 'Conversation' })).toContainText('<img src=x onerror=alert(1)>');
  await expect(page.locator('.workflow-workspace img')).toHaveCount(0);
  const sessionId = await page.getByLabel('Recent project sessions').inputValue();
  expect(sessionId).toMatch(/^[a-f0-9-]{36}$/);
  const projectPath = `/api/projects/${reportProject.id}`;
  const sessionPath = `${projectPath}/sessions/${sessionId}`;
  const planResponse = page.waitForResponse(response =>
    response.url().endsWith(`${projectPath}/migration-plans`) && response.request().method() === 'POST');
  await page.getByRole('button', { name: 'Generate migration plan', exact: true }).click();
  const createdPlan = await planResponse;
  expect(createdPlan.status()).toBe(201);
  const plan = await createdPlan.json();
  expect(plan.analysis_id).toBe(savedAnalysis.id);
  await expect(page.getByRole('button', { name: 'Prepare task proposal' })).toBeEnabled();
  await page.getByRole('button', { name: 'Prepare task proposal' }).click();
  const approvalCard = page.getByRole('region', { name: 'Task approval' });
  await expect(approvalCard.getByRole('button', { name: 'Approve proposal' })).toBeDisabled();
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 1000 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
    await page.screenshot({ path: `test-results/workflow-approval-${width}.png`, fullPage: true });
  }
  await approvalCard.getByRole('checkbox').check();
  await approvalCard.getByRole('button', { name: 'Approve proposal' }).click();
  await expect(approvalCard.getByText('approved', { exact: true })).toBeVisible();
  const taskResponse = page.waitForResponse(response =>
    response.url().endsWith(`${sessionPath}/migration-task`) && response.request().method() === 'POST');
  await approvalCard.getByRole('button', { name: 'Create approved internal task' }).click();
  const createdTask = await taskResponse;
  expect(createdTask.status()).toBe(200);
  const { task } = await createdTask.json();
  expect(task.session_id).toBe(sessionId);
  const taskReceipt = `Internal task saved: ${task.id}`;
  await expect(approvalCard.getByText(taskReceipt, { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Reload workflow' }).click();
  await expect(approvalCard.getByText(taskReceipt, { exact: true })).toBeVisible();
  await page.reload();
  await page.getByRole('button', { name: /Upload walkthrough/ }).click();
  await page.getByRole('button', { name: 'Comparison', exact: true }).click();
  await page.getByRole('button', { name: /2 changes/ }).click();
  await expect(page.getByRole('heading', { name: 'Contract changes' })).toBeVisible();
  await page.getByLabel('Filter by severity').selectOption('breaking');
  await page.locator('.change-option').first().click();
  await page.getByRole('button', { name: 'Check saved analyses' }).click();
  await page.getByRole('button', { name: /Open saved run/ }).first().click();
  await expect(page.getByText(savedAnalysis.id, { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'View impact report', exact: true }).click();
  await page.getByRole('button', { name: 'Open migration workflow' }).click();
  await page.getByLabel('Recent project sessions').selectOption(sessionId);
  await expect(approvalCard.getByText(taskReceipt, { exact: true })).toBeVisible();
  await approvalCard.getByText('Exact proposal identity').click();
  await expect(approvalCard.getByText(plan.id, { exact: true })).toBeVisible();
  await expect(approvalCard.getByText(task.digest, { exact: true })).toBeVisible();
  await expect(approvalCard.getByRole('button', { name: 'Create approved internal task' })).toHaveCount(0);
  await test.step('Reject the same plan in a separate session and reopen both decisions', async () => {
    const sessions = page.getByLabel('Recent project sessions');
    const [created] = await Promise.all([
      page.waitForResponse(response =>
        response.url().endsWith(`${projectPath}/sessions`) && response.request().method() === 'POST'),
      page.getByRole('button', { name: 'Start review session' }).click(),
    ]);
    expect(created.ok()).toBeTruthy();
    const { id: rejectedId, project_id: owner } = await created.json();
    expect(owner).toBe(reportProject.id);
    expect(rejectedId).toMatch(/^[a-f0-9-]{36}$/);
    expect(rejectedId).not.toBe(sessionId);
    await expect(sessions).toHaveValue(rejectedId);
    const rejectedPath = `${projectPath}/sessions/${rejectedId}`;
    const [proposal] = await Promise.all([
      page.waitForResponse(response =>
        response.url().endsWith(`${rejectedPath}/approval`) && response.request().method() === 'POST'),
      page.getByRole('button', { name: 'Prepare task proposal' }).click(),
    ]);
    expect(proposal.ok()).toBeTruthy();
    expect(proposal.request().postDataJSON().plan_id).toBe(plan.id);
    await expect(approvalCard.getByText('pending', { exact: true })).toBeVisible();
    await approvalCard.getByText('Exact proposal identity').click();
    await expect(approvalCard.getByText(plan.id, { exact: true })).toBeVisible();
    const reject = approvalCard.getByRole('button', { name: 'Reject proposal' });
    await expect(reject).toBeEnabled();
    const [decision] = await Promise.all([
      page.waitForResponse(response =>
        response.url().endsWith(`${rejectedPath}/approval/decision`) && response.request().method() === 'POST',
      { timeout: 10_000 }),
      // A live workflow refresh can temporarily disable the button after the assertion.
      reject.click(),
    ]);
    expect(decision.ok()).toBeTruthy();
    expect(decision.request().postDataJSON().decision).toBe('reject');
    const rejection = approvalCard.getByText('Rejected. No task will be created from this proposal.');
    await expect(rejection).toBeVisible();
    await sessions.selectOption(sessionId);
    await expect(approvalCard.getByText(taskReceipt, { exact: true })).toBeVisible();
    await sessions.selectOption(rejectedId);
    await expect(rejection).toBeVisible();
    await expect(approvalCard.getByRole('button', { name: 'Create approved internal task' })).toHaveCount(0);
    await expect(approvalCard.getByRole('button', { name: 'Approve proposal' })).toHaveCount(0);
    expect((await page.request.get(`${rejectedPath}/migration-task`)).status()).toBe(404);
  });
  await page.getByRole('button', { name: 'Projects', exact: true }).click();
  await page.getByRole('button', { name: /Customer API migration/ }).click();
  await page.getByRole('button', { name: 'Manage contracts' }).click();
  await expect(page.getByText('No contracts yet')).toBeVisible();
  await expect(page.getByLabel('Baseline version')).toHaveValue('');
  await expect(page.getByLabel('Candidate version')).toHaveValue('');
});

// SPDX-FileCopyrightText: 2026 HouHackathon-CHP
// SPDX-License-Identifier: Apache-2.0
import { test, expect } from '@playwright/test';
import fs from 'node:fs';
const bundle = JSON.parse(fs.readFileSync(new URL('../../web/public/procurement.bundle.json', import.meta.url)));
const installation = { id: 'procurement', name: bundle.manifest.name, enabled: true, version: '1.0.0', models: bundle.manifest.models };
const cors = { 'Access-Control-Allow-Origin': 'http://localhost:3000', 'Access-Control-Allow-Headers': 'Authorization,Content-Type,Idempotency-Key', 'Access-Control-Allow-Methods': 'GET,POST,PATCH,OPTIONS' };

async function loginFixture(page, roles) {
  const jwt = `${Buffer.from('{}').toString('base64url')}.${Buffer.from(JSON.stringify({ sub: 'test-user', tenant_id: 'procure-demo', realm_access: { roles } })).toString('base64url')}.fixture`;
  await page.addInitScript(({ access_token, profile }) => {
    sessionStorage.setItem('oidc.user:http://localhost:8081/realms/dxos:dxos-web', JSON.stringify({
      access_token, profile, token_type: 'Bearer', expires_at: Math.floor(Date.now() / 1000) + 3600,
    }));
  }, { access_token: jwt, profile: { sub: 'test-user', preferred_username: 'Demo user' } });
}

test('anonymous sees a standalone procurement portal', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: /Một đề nghị/ })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Đăng nhập bằng DX-OS' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Đề nghị mới' })).toHaveCount(0);
});

test('requester creates from the package form with an idempotency key', async ({ page }) => {
  await loginFixture(page, ['purchase_requester']);
  let created;
  const item = { id: 'case-1', package: 'procurement', version: '1.0.0', model: 'request', state: 'budget_review',
    payload: {}, form: bundle.forms.request, permissions: { edit: false }, bpmn: { completed: false, tasks: [] }, history: [] };
  await page.route('http://localhost:8000/api/**', async route => {
    const req = route.request(), path = new URL(req.url()).pathname;
    if (req.method() === 'OPTIONS') return route.fulfill({ status: 204, headers: cors });
    if (req.method() === 'POST') {
      expect(req.headers()['idempotency-key']).toBeTruthy();
      created = req.postDataJSON().payload; item.payload = created;
      return route.fulfill({ json: item, status: 201, headers: cors });
    }
    return route.fulfill({ json: path.endsWith('/form') ? bundle.forms.request : path.endsWith('/packages') ? [installation] : path.endsWith('/case-1') ? item : created ? [item] : [], headers: cors });
  });
  await page.goto('/');
  await page.getByLabel('Hàng hóa hoặc dịch vụ cần mua *').fill('Máy tính phòng đào tạo');
  await page.getByLabel('Bộ phận đề nghị *').fill('Đào tạo');
  await page.getByLabel('Số lượng *').selectOption('5');
  await page.getByLabel('Khoảng ngân sách dự kiến *').selectOption('20–100 triệu đồng');
  await page.getByLabel('Lý do và yêu cầu sử dụng *').fill('Bổ sung máy cho phòng thực hành');
  await page.getByRole('button', { name: 'Gửi đề nghị mua sắm' }).click();
  await expect(page.getByRole('status')).toContainText('Đề nghị đã chuyển');
  expect(created.quantity).toBe('5');
  expect(created.item).toBe('Máy tính phòng đào tạo');
  await expect(page.getByRole('heading', { name: 'Máy tính phòng đào tạo' })).toBeVisible();
  await page.screenshot({ path: 'test-results/procurement-portal.png', fullPage: true });
});

test('administrator can install the declarative package', async ({ page }) => {
  await loginFixture(page, ['admin']);
  let installed = false;
  await page.route('http://localhost:8000/api/**', async route => {
    const req = route.request(), path = new URL(req.url()).pathname;
    if (req.method() === 'OPTIONS') return route.fulfill({ status: 204, headers: cors });
    if (req.method() === 'POST') {
      expect(req.postDataJSON().manifest.id).toBe('procurement');
      if (!path.endsWith('/validate')) installed = true;
      return route.fulfill({ status: path.endsWith('/validate') ? 200 : 201, json: { valid: true }, headers: cors });
    }
    return route.fulfill({ json: path.endsWith('/form') ? bundle.forms.request : path.endsWith('/packages') && installed ? [installation] : [], headers: cors });
  });
  await page.goto('/');
  await page.getByRole('button', { name: 'Cài và kích hoạt gói' }).click();
  await expect(page.getByRole('status')).toContainText('Gói đã được kích hoạt');
  await expect(page.getByRole('button', { name: 'Vô hiệu hóa gói' })).toBeEnabled();
});

test('installed form metadata can add a field without changing the portal', async ({ page }) => {
  await loginFixture(page, ['purchase_requester']);
  const form = structuredClone(bundle.forms.request);
  form.fields.cost_center = { type: 'string', label: 'Mã trung tâm chi phí', required: true, max_length: 100 };
  await page.route('http://localhost:8000/api/**', route => {
    const path = new URL(route.request().url()).pathname;
    return route.fulfill({ headers: cors, json: path.endsWith('/form') ? form : path.endsWith('/packages') ? [installation] : [] });
  });
  await page.goto('/');
  await expect(page.getByLabel('Mã trung tâm chi phí *')).toBeVisible();
});

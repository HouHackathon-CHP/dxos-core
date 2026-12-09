// SPDX-FileCopyrightText: 2026 HouHackathon-CHP
// SPDX-License-Identifier: Apache-2.0
import { UserManager, WebStorageStateStore } from 'oidc-client-ts';

export const apiBase = import.meta.env.VITE_DXOS_API_URL || 'http://localhost:8000';
export const portalHome = import.meta.env.BASE_URL;
export const callbackPath = `${portalHome}auth/callback`;
export const manager = new UserManager({
  authority: import.meta.env.VITE_DXOS_AUTHORITY || 'http://localhost:8081/realms/dxos',
  client_id: 'dxos-web', redirect_uri: `${location.origin}${callbackPath}`,
  post_logout_redirect_uri: `${location.origin}${portalHome}`, response_type: 'code', scope: 'openid profile email',
  loadUserInfo: false, automaticSilentRenew: false,
  userStore: new WebStorageStateStore({ store: sessionStorage }),
});
export function claims(user) {
  if (!user?.access_token) return {};
  try { return JSON.parse(atob(user.access_token.split('.')[1].replaceAll('-', '+').replaceAll('_', '/'))); }
  catch { return {}; }
}
export async function api(path, user, options = {}) {
  if (!user || user.expired) throw new Error('Phiên đăng nhập hết hạn. Vui lòng đăng nhập lại.');
  const response = await fetch(apiBase + path, { signal: AbortSignal.timeout(30000), ...options, headers: {
    Authorization: `Bearer ${user.access_token}`, ...(options.body ? { 'Content-Type': 'application/json' } : {}), ...options.headers,
  } });
  const result = await response.json();
  if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : JSON.stringify(result.detail ?? result));
  return result;
}

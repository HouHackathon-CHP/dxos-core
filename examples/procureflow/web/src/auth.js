// SPDX-FileCopyrightText: 2026 HouHackathon-CHP
// SPDX-License-Identifier: Apache-2.0
import { UserManager, WebStorageStateStore } from 'oidc-client-ts';

export const apiBase = import.meta.env.VITE_DXOS_API_URL || 'http://localhost:8000';
export const portalHome = import.meta.env.BASE_URL;
export const callbackPath = `${portalHome}auth/callback`;
class SessionManager extends UserManager {
  // Timer renewal and concurrent API calls must share one refresh token exchange.
  signinSilent(args) {
    if (!this.renewal) this.renewal = super.signinSilent(args).finally(() => { this.renewal = null; });
    return this.renewal;
  }
}
export const manager = new SessionManager({
  authority: import.meta.env.VITE_DXOS_AUTHORITY || 'http://localhost:8081/realms/dxos',
  client_id: 'dxos-web', redirect_uri: `${location.origin}${callbackPath}`,
  silent_redirect_uri: `${location.origin}${callbackPath}`,
  post_logout_redirect_uri: `${location.origin}${portalHome}`, response_type: 'code', scope: 'openid profile email',
  loadUserInfo: false, automaticSilentRenew: true, accessTokenExpiringNotificationTimeInSeconds: 60,
  userStore: new WebStorageStateStore({ store: sessionStorage }),
});
export async function sessionUser(allowSso = false) {
  const user = await manager.getUser();
  if (!user && !allowSso) return null;
  if (user && !user.expired && user.expires_in > 30) return user;
  try { return await manager.signinSilent(); }
  catch (error) {
    if (!user) return null; // SSO discovery is optional for an anonymous visitor.
    if (['login_required', 'interaction_required', 'invalid_grant', 'session_state_changed'].includes(error.error)) {
      await manager.removeUser();
      return null;
    }
    throw error;
  }
}
export function claims(user) {
  if (!user?.access_token) return {};
  try { return JSON.parse(atob(user.access_token.split('.')[1].replaceAll('-', '+').replaceAll('_', '/'))); }
  catch { return {}; }
}
export async function api(path, user, options = {}) {
  const current = await sessionUser();
  if (!current) throw new Error('Phiên đăng nhập hết hạn. Vui lòng đăng nhập lại.');
  if (!user || current.profile.sub !== user.profile.sub || claims(current).tenant_id !== claims(user).tenant_id) {
    throw new Error('Tài khoản đã thay đổi. Vui lòng tải lại trang.');
  }
  const response = await fetch(apiBase + path, { signal: AbortSignal.timeout(30000), ...options, headers: {
    Authorization: `Bearer ${current.access_token}`, ...(options.body ? { 'Content-Type': 'application/json' } : {}), ...options.headers,
  } });
  const result = await response.json();
  if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : JSON.stringify(result.detail ?? result));
  return result;
}

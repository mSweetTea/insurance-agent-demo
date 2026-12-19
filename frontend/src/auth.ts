import { request } from './api';
import type { AuthSession } from './types';

export function login(username: string, password: string) {
  return request<AuthSession>('/auth/login', {
    method: 'POST',
    body: JSON.stringify({ username, password }),
  });
}

export function register(username: string, email: string, password: string) {
  return request<AuthSession>('/auth/register', {
    method: 'POST',
    body: JSON.stringify({ username, email, password }),
  });
}

export function currentSession(signal: AbortSignal) {
  return request<AuthSession>('/auth/me', { signal });
}

export function logout() {
  return request<void>('/auth/logout', { method: 'POST' });
}

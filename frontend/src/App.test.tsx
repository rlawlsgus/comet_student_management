import { render, screen } from '@testing-library/react';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import App from './App';

beforeEach(() => {
  // 로그인 안 된 상태: 프로필 조회는 401
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => new Response(JSON.stringify({ detail: 'unauthorized' }), { status: 401 }))
  );
  window.history.pushState({}, '', '/');
});

afterEach(() => {
  vi.unstubAllGlobals();
});

test('로그인하지 않으면 로그인 화면을 보여준다', async () => {
  render(<App />);
  expect(await screen.findByRole('button', { name: /로그인/ })).toBeInTheDocument();
});

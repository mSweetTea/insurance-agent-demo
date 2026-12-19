import { message, Spin } from 'antd';
import { useCallback, useEffect, useRef, useState } from 'react';

import { AdvisorPage } from './AdvisorPage';
import { ApiError } from './api';
import { ApplicationPage } from './ApplicationPage';
import { currentSession } from './auth';
import { HomePage } from './HomePage';
import type { AuthSession } from './types';

function navigate(path: string) {
  window.history.pushState({}, '', path);
  window.dispatchEvent(new PopStateEvent('popstate'));
}

function applyPath(target: { productId: string; planId: string; itemId: string }) {
  const params = new URLSearchParams({
    product_id: target.productId,
    plan_id: target.planId,
    item_id: target.itemId,
  });
  return `/apply?${params.toString()}`;
}

export default function App() {
  const [path, setPath] = useState(window.location.pathname);
  const [session, setSession] = useState<AuthSession | null>();
  const channel = useRef<BroadcastChannel | null>(null);

  useEffect(() => {
    const updatePath = () => setPath(window.location.pathname);
    window.addEventListener('popstate', updatePath);
    return () => window.removeEventListener('popstate', updatePath);
  }, []);

  useEffect(() => {
    let controller: AbortController;
    function restoreSession() {
      controller?.abort();
      controller = new AbortController();
      const { signal } = controller;
      setSession(undefined);
      currentSession(signal)
        .then((value) => {
          if (!signal.aborted) setSession(value);
        })
        .catch((reason) => {
          if (signal.aborted) return;
          setSession(null);
          if (!(reason instanceof ApiError && reason.status === 401)) {
            void message.error('无法获取登录状态，请检查服务连接后刷新');
          }
        });
    }

    // 标签页间只发送变更通知，始终向后端确认当前账号。
    if ('BroadcastChannel' in window) {
      channel.current = new BroadcastChannel('insurance-auth');
      channel.current.onmessage = () => {
        if (window.location.pathname !== '/') navigate('/');
        restoreSession();
      };
    }
    const onPageShow = (event: PageTransitionEvent) => {
      if (event.persisted) restoreSession();
    };
    window.addEventListener('pageshow', onPageShow);
    restoreSession();
    return () => {
      controller.abort();
      channel.current?.close();
      window.removeEventListener('pageshow', onPageShow);
    };
  }, []);

  function authenticated(nextSession: AuthSession) {
    setSession(nextSession);
    channel.current?.postMessage('changed');
  }

  function loggedOut() {
    setSession(null);
    channel.current?.postMessage('changed');
    if (path !== '/') navigate('/');
  }

  const sessionExpired = useCallback(() => {
    setSession(null);
    navigate('/');
    void message.info('登录已过期，请重新登录');
  }, []);

  if (session === undefined) return <Spin fullscreen tip="正在确认登录状态" />;

  if (path === '/advisor' && session) {
    return (
      <AdvisorPage
        key={session.user.id}
        session={session}
        onBack={() => navigate('/')}
        onLogout={loggedOut}
        onSessionExpired={sessionExpired}
        onApplyProduct={(target) => navigate(applyPath(target))}
      />
    );
  }

  if (path === '/apply' && session) {
    return (
      <ApplicationPage
        key={session.user.id}
        session={session}
        onBack={() => navigate('/advisor')}
        onLogout={loggedOut}
        onSessionExpired={sessionExpired}
      />
    );
  }

  return (
    <HomePage
      key={path}
      session={session}
      initialAuthOpen={path === '/advisor' || path === '/apply'}
      onAuthenticated={authenticated}
      onLogout={loggedOut}
      onConsult={() => navigate('/advisor')}
    />
  );
}

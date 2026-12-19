import { Button, message } from 'antd';
import { useState } from 'react';

import { logout } from './auth';
import type { AuthSession } from './types';

interface AccountActionsProps {
  session: AuthSession;
  onLogout: () => void;
}

export function AccountActions({ session, onLogout }: AccountActionsProps) {
  const [busy, setBusy] = useState(false);
  const name = session.user.displayName || session.user.username;

  async function signOut() {
    setBusy(true);
    try {
      await logout();
      onLogout();
    } catch {
      void message.error('退出失败，请检查网络后重试');
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <span className="user-name" title={name}>{name}</span>
      <Button type="text" loading={busy} onClick={signOut}>退出</Button>
    </>
  );
}

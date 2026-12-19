import { LockOutlined, MailOutlined, UserOutlined } from '@ant-design/icons';
import { Alert, Button, Form, Input, Modal } from 'antd';
import { useState } from 'react';

import { ApiError } from './api';
import { login, register } from './auth';
import type { AuthSession } from './types';

export type AuthMode = 'login' | 'register';

interface AuthModalProps {
  initialMode: AuthMode;
  onCancel: () => void;
  onSuccess: (session: AuthSession) => void;
}

interface AuthFormValues {
  username: string;
  email: string;
  password: string;
  confirmPassword: string;
}

export function AuthModal({ initialMode, onCancel, onSuccess }: AuthModalProps) {
  const [mode, setMode] = useState(initialMode);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const registering = mode === 'register';

  async function submit(values: AuthFormValues) {
    if (submitting) return;
    setSubmitting(true);
    setError(null);
    try {
      const username = values.username.trim();
      const session = registering
        ? await register(username, values.email.trim(), values.password)
        : await login(username, values.password);
      onSuccess(session);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : '无法连接服务器，请稍后重试');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Modal
      open
      className="auth-modal"
      title={registering ? '注册安心保账号' : '登录安心保'}
      footer={null}
      width={420}
      onCancel={onCancel}
      closable={!submitting}
      maskClosable={!submitting}
      keyboard={!submitting}
      centered
    >
      <p className="auth-modal__intro">
        {registering ? '注册后自动登录，可随时查看你的咨询记录和方案。' : '登录后可向智能顾问咨询，查看历史记录和方案。'}
      </p>
      {error && <Alert className="auth-modal__alert" type="error" message={error} showIcon />}
      <Form<AuthFormValues>
        key={mode}
        layout="vertical"
        onFinish={submit}
        requiredMark={false}
        disabled={submitting}
        onValuesChange={() => setError(null)}
      >
        <Form.Item
          label={registering ? '用户名' : '用户名或邮箱'}
          name="username"
          normalize={(value: string) => value.trim()}
          rules={[
            { required: true, message: registering ? '请输入用户名' : '请输入用户名或邮箱' },
            ...(registering ? [{
              pattern: /^[a-zA-Z0-9_\u4e00-\u9fff-]{2,32}$/,
              message: '请输入 2–32 位中文、字母、数字、下划线或短横线',
            }] : []),
          ]}
        >
          <Input
            prefix={<UserOutlined />}
            size="large"
            autoComplete="username"
            maxLength={registering ? 32 : 160}
            placeholder={registering ? '2–32 位，支持中文' : '请输入用户名或邮箱'}
          />
        </Form.Item>
        {registering && (
          <Form.Item
            label="邮箱"
            name="email"
            normalize={(value: string) => value.trim()}
            rules={[
              { required: true, message: '请输入邮箱' },
              { type: 'email', message: '请输入有效的邮箱地址' },
            ]}
          >
            <Input prefix={<MailOutlined />} size="large" autoComplete="email" maxLength={160} placeholder="请输入邮箱" />
          </Form.Item>
        )}
        <Form.Item
          label="密码"
          name="password"
          rules={[
            { required: true, whitespace: true, message: '请输入密码' },
            ...(registering ? [{ min: 8, message: '密码至少需要 8 位' }] : []),
          ]}
        >
          <Input.Password
            prefix={<LockOutlined />}
            size="large"
            autoComplete={registering ? 'new-password' : 'current-password'}
            maxLength={128}
            placeholder={registering ? '至少 8 位' : '请输入密码'}
          />
        </Form.Item>
        {registering && (
          <Form.Item
            label="确认密码"
            name="confirmPassword"
            dependencies={['password']}
            rules={[
              { required: true, message: '请再次输入密码' },
              ({ getFieldValue }) => ({
                async validator(_, value) {
                  if (value && value !== getFieldValue('password')) throw new Error('两次输入的密码不一致');
                },
              }),
            ]}
          >
            <Input.Password
              prefix={<LockOutlined />} size="large" maxLength={128}
              autoComplete="new-password" placeholder="请再次输入密码"
            />
          </Form.Item>
        )}
        <Button block type="primary" htmlType="submit" size="large" loading={submitting}>
          {registering ? '注册并登录' : '登录'}
        </Button>
      </Form>
      <div className="auth-modal__switch">
        {registering ? '已有账号？' : '还没有账号？'}
        <Button
          type="link"
          disabled={submitting}
          onClick={() => {
            setError(null);
            setMode(registering ? 'login' : 'register');
          }}
        >
          {registering ? '去登录' : '立即注册'}
        </Button>
      </div>
    </Modal>
  );
}

import {
  ArrowLeftOutlined,
  CheckCircleOutlined,
  FileTextOutlined,
  HeartOutlined,
  IdcardOutlined,
  PayCircleOutlined,
  SafetyCertificateOutlined,
} from '@ant-design/icons';
import { Alert, Button, Spin, Steps } from 'antd';
import { useEffect, useState } from 'react';

import { AccountActions } from './AccountActions';
import { ApiError, getInsurancePlan, markPlanItemInsured } from './api';
import type { AuthSession } from './types';

interface ApplicationPageProps {
  session: AuthSession;
  onLogout: () => void;
  onBack: () => void;
  onSessionExpired: () => void;
}

const APPLICATION_STEPS = [
  { title: '保费试算', icon: <PayCircleOutlined /> },
  { title: '客户告知', icon: <FileTextOutlined /> },
  { title: '健康告知', icon: <HeartOutlined /> },
  { title: '保单信息', icon: <IdcardOutlined /> },
  { title: '确认支付', icon: <CheckCircleOutlined /> },
];

export function ApplicationPage({ session, onBack, onLogout, onSessionExpired }: ApplicationPageProps) {
  const params = new URLSearchParams(window.location.search);
  const productId = params.get('product_id');
  const planId = params.get('plan_id');
  const itemId = params.get('item_id');
  const [currentStep, setCurrentStep] = useState(0);
  const [paying, setPaying] = useState(false);
  const [paid, setPaid] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [productName, setProductName] = useState<string | null>(null);

  useEffect(() => {
    if (!planId || !itemId || !productId) {
      setError('缺少方案信息，请从自己的保险方案进入投保流程。');
      return;
    }
    const controller = new AbortController();
    getInsurancePlan(planId, controller.signal)
      .then((plan) => {
        if (controller.signal.aborted) return;
        const item = plan.items.find((entry) => entry.id === itemId && String(entry.product_id) === productId);
        if (!item) {
          setError('该产品不在当前方案内，请返回顾问重新选择。');
          return;
        }
        setProductName(item.product_name);
        setPaid(item.status === 'insured');
      })
      .catch((reason) => {
        if (controller.signal.aborted) return;
        if (reason instanceof ApiError && reason.status === 401) {
          onSessionExpired();
          return;
        }
        setError('无法访问该方案，请返回顾问重新选择。');
      });
    return () => controller.abort();
  }, [planId, itemId, productId, onSessionExpired]);

  async function pay() {
    if (!productName || !planId || !itemId || paying || paid) return;
    setPaying(true);
    setError(null);
    try {
      await markPlanItemInsured(planId, itemId);
      setPaid(true);
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) {
        onSessionExpired();
        return;
      }
      setError(reason instanceof Error ? reason.message : '支付失败，请稍后重试');
    } finally {
      setPaying(false);
    }
  }

  const isLastStep = currentStep === APPLICATION_STEPS.length - 1;

  return (
    <div className="application-page">
      <header className="advisor-header">
        <div className="brand">
          <span className="brand__mark"><SafetyCertificateOutlined /></span>
          <span><strong>安心保</strong><small>投保流程</small></span>
        </div>
        <div>
          <AccountActions session={session} onLogout={onLogout} />
          <Button icon={<ArrowLeftOutlined />} onClick={onBack}>返回顾问</Button>
        </div>
      </header>

      <main className="application-shell">
        <section className="application-header">
          <div>
            <span>当前产品</span>
            <h1>{productName ?? (error ? '方案不可用' : '正在加载方案')}</h1>
            <p>投保以页面流程为主，顾问负责解释条款、填写项和注意事项。</p>
          </div>
        </section>

        <section className="application-flow">
          <Steps current={paid ? APPLICATION_STEPS.length : currentStep} items={APPLICATION_STEPS} />
          {error ? <Alert showIcon type="error" message={error} /> : null}
          {!productName ? (error ? null : <Spin />) : paid ? (
            <Alert
              showIcon
              type="success"
              message="已完成模拟投保"
              description="方案中该产品的状态已更新，本次演示不产生实际扣款或保单。"
            />
          ) : (
            <div className="application-step-body">
              <h2>{APPLICATION_STEPS[currentStep].title}</h2>
              <p>演示版本暂不填写本步骤内容，点击按钮直接进入下一步。</p>
              <div className="application-actions">
                {currentStep > 0 ? (
                  <Button onClick={() => setCurrentStep((step) => step - 1)}>上一步</Button>
                ) : null}
                {isLastStep ? (
                  <Button
                    type="primary"
                    icon={<PayCircleOutlined />}
                    loading={paying}
                    disabled={!planId || !itemId}
                    onClick={() => void pay()}
                  >
                    支付
                  </Button>
                ) : (
                  <Button type="primary" onClick={() => setCurrentStep((step) => step + 1)}>
                    下一步
                  </Button>
                )}
              </div>
            </div>
          )}
        </section>
      </main>
    </div>
  );
}

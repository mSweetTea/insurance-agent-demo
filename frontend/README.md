# frontend

React + Ant Design 保险商城和智能客服前端。

## 本地运行

先按照[项目说明](../README.md)启动 FastAPI，再在 `frontend` 目录执行

```powershell
npm install
npm run dev
```

打开 [http://localhost:5173](http://localhost:5173)，可直接浏览商品。点击“注册”创建账号。登录时输入用户名或邮箱，再输入密码。登录后可咨询顾问、查看自己的对话和确认保存方案。投保流程为演示。

## 后端地址配置

本地开发默认代理到 `http://127.0.0.1:8001`。如需覆盖，创建 `.env.local` 后修改 `VITE_BACKEND_HOST` 和 `VITE_BACKEND_PORT`。

容器运行时通过 `BACKEND_HOST` 和 `BACKEND_PORT` 配置 Nginx 代理目标，默认值为 `backend:8001`。普通请求和流式请求均使用同源的 `/api` 代理及登录 Cookie。请保留浏览器的 Host 和原始协议。

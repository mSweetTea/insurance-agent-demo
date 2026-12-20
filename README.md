# insurance-agent · 安心保智能保险顾问

基于 LangGraph、FastAPI 和 React 的保险咨询项目。项目结合保险产品数据与条款知识库，探索如何通过对话介绍产品、检索条款，并辅助生成保险方案。

## 项目截图

### 保险产品展示

![安心保保险产品展示与险种筛选](docs/screenshots/products-top.png)

### 智能顾问推荐

![智能顾问根据用户需求筛选并推荐产品](docs/screenshots/advisor-recommendation.png)

### 条款问答与引用

![保险条款问答及对应的条款引用来源](docs/screenshots/clause-citations.png)

### 方案确认

![用户确认保险方案后再保存](docs/screenshots/plan-confirmation.png)

<details>
<summary>更多界面截图</summary>

![保险产品列表中的更多产品](docs/screenshots/products-more.png)

![用户注册界面](docs/screenshots/register.png)

![用户登录界面](docs/screenshots/login.png)

![保险方案保存结果](docs/screenshots/plan-saved.png)

</details>

## 功能

- **用户账号**：注册后自动登录，支持用户名或邮箱加密码登录、刷新恢复登录状态和退出。聊天记录与保险方案按当前账号隔离。
- **智能咨询**：识别用户意图，将请求路由到闲聊、保险咨询等处理流程。
- **保险方案**：根据用户需求查询候选产品，生成方案，并在用户确认后保存。
- **条款检索**：通过 RAG 检索指定产品的条款，展示检索来源。
- **对话管理**：创建、查看、重命名和删除会话，支持流式响应与历史记录。
- **产品展示**：浏览和筛选保险产品。

投保是演示流程，仅更新本人方案内的产品状态，不会扣款或签发保单。理赔和转人工目前是占位流程。

## 工作流程

1. 用户在前端发起咨询，请求通过 FastAPI 的流式接口进入 LangGraph 工作流。
2. 意图路由根据当前问题和对话上下文，选择闲聊、保险咨询等处理路径。
3. 保险顾问按需查询产品资料和保险条款，为回答附上对应来源；生成方案后，需要用户确认才能保存。
4. 会话元数据、产品信息及方案等存储在 PostgreSQL；LangGraph Checkpointer 保存对话状态。

### 条款知识库如何工作

知识库构建时，项目使用 MinerU 解析保险条款 PDF，整理为 Markdown，按标题划分父块，再划分较小的子块。子块写入 Milvus，父块写入 PostgreSQL。

检索时，应用通过 Milvus 进行稠密向量与 BM25 混合检索，并使用 DashScope 模型重排结果，再根据子块关联的 ID 取回父块，为回答提供上下文和引用信息。实际结果取决于条款数据质量、模型与外部服务状态。

## 技术栈

| 部分 | 技术 |
| --- | --- |
| 前端 | React、TypeScript、Vite、Ant Design |
| 后端 | Python 3.14+、FastAPI、LangChain、LangGraph |
| 数据与状态 | PostgreSQL、SQLAlchemy、LangGraph PostgreSQL Checkpointer |
| 条款知识库 | Milvus、Ollama Embeddings、MinerU、DashScope 重排模型 |
| 基础设施 | Docker Compose、etcd、MinIO |

## 项目结构

```text
.
├── agent-service/          # FastAPI、智能体、RAG 和测试
│   ├── app/agents/         # 意图路由、保险顾问与工具
│   ├── app/modules/        # 产品、会话、对话等业务模块
│   ├── app/rag/            # 文档处理与条款检索
│   └── scripts/ingest_rag.py
├── frontend/               # React 前端
└── deploy/                 # 基础设施编排和数据库初始化脚本
```

## 本地运行

以下示例使用 PowerShell，命令从仓库根目录开始执行。需要先安装 Docker、Node.js、Python 3.14+、uv 和 Ollama，并准备 DeepSeek、MinerU 等服务的凭据。使用其他主机上的基础设施时，还需要确保运行后端的机器可以访问对应端口。

### 运行环境概览

| 服务 | 用途 | 默认位置或端口 |
| --- | --- | --- |
| 前端 | 产品展示与对话界面 | `localhost:5173` |
| FastAPI | 提供账号、产品、会话、对话与方案 API | `127.0.0.1:8001` |
| PostgreSQL | 业务数据、父知识块和对话状态 | `5432` |
| Milvus | 存储与检索子知识块 | `19530` |
| Ollama | 运行文本嵌入模型 | 应用所在机器上的 Ollama 服务 |
| Attu | Milvus 可视化管理界面 | `3000` |

以上端口可以在各自配置中调整。前后端在本机运行时，PostgreSQL 和 Milvus 可以部署在本机、虚拟机或其他可访问的主机上；关键是后端的 `DB_HOST`、`MILVUS_HOST` 和端口与实际服务一致。

### 1. 启动基础设施

首次启动前在 `deploy` 下准备两份本地配置。已有配置时请保留原文件。

```powershell
Copy-Item -LiteralPath deploy/env.example -Destination deploy/.env
Copy-Item -LiteralPath deploy/milvus/user.example.yaml -Destination deploy/milvus/user.yaml
```

填写 `deploy/.env` 中的数据库密码、MinIO 用户名和密码。请为两个服务设置不同的密码。将 DashScope API Key 填入 `deploy/milvus/user.yaml` 的 `apikey`。两份本地配置均已加入 Git 忽略规则。

默认端口只绑定本机回环地址。基础设施部署在虚拟机上时，可通过受信任的端口转发连接。

完成配置后，从仓库根目录运行下面的命令。

```powershell
cd deploy
docker compose up -d
docker compose ps
cd ..
```

此 Compose 配置启动 PostgreSQL、Milvus 及其依赖，以及 Attu 管理界面；不包含前后端应用。PostgreSQL 初始化脚本只会在数据卷首次初始化时自动执行。使用已有数据库或数据卷时，请自行确认表结构和数据已准备好。

已有数据库沿用原来的 `users`、`chat_threads` 和保险方案表。后端首次启动会检查并补建 `user_sessions` 表。如果应用账号没有建表权限，请由管理员单独执行 [03-init-auth-schema.sql](deploy/postgres/init/03-init-auth-schema.sql)。无需清空数据卷或重跑演示数据脚本。

### 2. 配置并启动后端

在 `agent-service/.env` 中创建配置（以下值仅为示例，密钥请替换为自己的值）：

```dotenv
APP_NAME=安心保
APP_HOST=127.0.0.1
APP_PORT=8001
APP_DEBUG=false

DB_HOST=127.0.0.1
DB_PORT=5432
DB_NAME=insurance
DB_USER=insurance
DB_PASSWORD=your_postgres_password

MILVUS_HOST=127.0.0.1
MILVUS_PORT=19530
DEEPSEEK_API_KEY=your_deepseek_api_key
CHAT_MODEL=deepseek-v4-flash
MINERU_TOKEN=your_mineru_token
```

数据库账号、密码和端口需要与实际部署一致；其中 `DB_PASSWORD` 必须与 `deploy/.env` 的 `POSTGRES_PASSWORD` 一致。Milvus 部署在其他机器时，将 `MILVUS_HOST` 改为该机器可访问的地址。`CHAT_MODEL` 应填写账户可使用的 DeepSeek 模型。

配置项用途：

| 配置项 | 用途 |
| --- | --- |
| `APP_NAME`、`APP_HOST`、`APP_PORT` | 后端应用名称和监听地址 |
| `AUTH_COOKIE_SECURE` | 本地 HTTP 默认关闭，HTTPS 部署设为 `true` |
| `DB_HOST`、`DB_PORT`、`DB_NAME`、`DB_USER`、`DB_PASSWORD` | PostgreSQL 连接参数 |
| `MILVUS_HOST`、`MILVUS_PORT` | Milvus 连接地址 |
| `DEEPSEEK_API_KEY`、`CHAT_MODEL` | 对话模型的凭据与模型名称 |
| `MINERU_TOKEN` | 文档解析服务凭据 |

后端从 `agent-service/.env` 读取配置。该文件包含凭据，不应上传到 GitHub。

```powershell
cd agent-service
uv sync
uv run python -m app.main
```

服务启动后，访问 `http://127.0.0.1:8001/docs` 查看 API 文档，或访问 `http://127.0.0.1:8001/health` 查看健康检查。启动时需要能够连接 PostgreSQL 和 Milvus。

### 3. 启动前端

另开一个终端，在仓库根目录执行：

```powershell
cd frontend
npm install
npm run dev
```

打开 Vite 输出的地址，默认是 `http://localhost:5173`。开发环境默认将 `/api` 代理到 `127.0.0.1:8001`；可以在 `frontend/.env.local` 中设置 `VITE_BACKEND_HOST` 和 `VITE_BACKEND_PORT`。

首次使用点击“注册”，输入用户名、邮箱和 8–128 位密码。用户名支持 2–32 位中文、字母、数字、下划线和短横线。原演示登录在浏览器中保存的用户信息不会被用于认证或分配给新账号。游客可浏览产品，登录后可咨询顾问。首页、顾问页和投保页均可退出。

登录会话有效期为 7 天。密码使用 Argon2id 哈希，浏览器以 HttpOnly Cookie 携带随机凭证，服务端仅保存凭证摘要。退出时撤销当前会话。前后端使用同源代理，代理需要保留浏览器的 Host（含端口）和原始协议，以便后端检查写请求来源。

### 4. 构建条款知识库

条款检索需要先准备产品数据及对应 PDF。将 PDF 放在 `agent-service/data/raw/kb/`，文件名需与数据库中的产品条款文件名对应。启动 Ollama 并准备 `qwen3-embedding:0.6b` 模型，然后在 `agent-service` 目录运行：

```powershell
ollama pull qwen3-embedding:0.6b
uv run python scripts/ingest_rag.py
```

该脚本会处理数据库中的产品条款，并更新对应产品的知识块。解析和模型调用需要有效的服务凭据；Milvus 重排还需要配置可用的 DashScope 凭据。请勿将真实密钥提交到仓库。

Compose 中 `./milvus/user.yaml` 会以只读方式挂载到 Milvus 容器的 `/milvus/configs/user.yaml`。如果 Compose 运行在虚拟机上，`./milvus/user.yaml` 指的是虚拟机上相对于该 Compose 文件的路径，而不是 Windows 工作区里的同名文件。请在实际运行 Milvus 的环境中配置重排服务凭据，并确保容器可以连接对应服务。

## 主要 API

| 接口 | 说明 |
| --- | --- |
| `GET /health` | 健康检查 |
| `POST /api/v1/auth/register` | 提交 `username`、`email`、`password`，创建账号并登录 |
| `POST /api/v1/auth/login` | 提交 `username`（可填邮箱）和 `password` |
| `GET /api/v1/auth/me` | 查询当前登录用户，未登录返回 401 |
| `POST /api/v1/auth/logout` | 撤销当前登录会话，清除 Cookie |
| `GET /api/v1/products` | 查询产品列表 |
| `GET /api/v1/products/candidates` | 查询候选产品 |
| `/api/v1/chat-threads` | 创建、查询和管理会话 |
| `POST /api/v1/chat` | 与智能顾问对话（流式响应） |
| `GET /api/v1/insurance-plans/{plan_id}` | 查询本人方案及产品状态 |
| `PATCH /api/v1/insurance-plans/{plan_id}/items/{item_id}/insured` | 模拟投保，更新本人方案内指定产品的状态 |

完整参数和接口说明以运行中的 `/docs` 为准。

后续增加私有业务接口时，在 FastAPI 路由参数中声明 `user: CurrentUser`（来自 `app.modules.user.dependencies`），用 `user.id` 限定每次读写。请求头 `x-user-id` 不再作为身份依据。访问其他用户的资源与访问不存在的资源均返回 404。流式接口需要在发送响应头前完成归属校验。

在 `agent-service` 目录运行 `uv run python -m unittest discover -s tests`。需要验证数据库流程时，先在 PowerShell 设置 `$env:RUN_AUTH_DB_TESTS = '1'` 并使用具备创建 schema 权限的测试数据库。测试在独立 schema 中运行，结束时回滚。

## 常见问题

**启动时提示 Milvus 连接失败**：检查 `MILVUS_HOST` 和 `MILVUS_PORT` 是否指向实际运行的服务，以及容器状态、端口映射和网络。Windows 上可以用 `Test-NetConnection <主机地址> -Port 19530` 检查 TCP 连通性。

**数据库连接失败或缺少表**：检查 PostgreSQL 是否运行、连接参数是否一致，以及初始化 SQL 是否已在目标数据库执行。已有数据卷不会自动重新执行首次初始化脚本。

**有产品但查不到条款**：检查数据库产品记录及 PDF、Ollama 模型和 MinerU 是否准备好，确认已执行知识库构建脚本，并检查 Milvus 重排配置及外部服务连接。

**登录接口返回 404**：确认 Vite 代理指向已重启的新版后端，并在 `/docs` 中检查是否出现 `/api/v1/auth/login`。如果写请求返回 403，检查是否通过同源代理访问、Host 和协议是否正确转发。

## 说明

- `.env`、本地数据和模型文件不包含在仓库中，需要自行准备。
- 本项目处于开发阶段，运行前请检查外部服务、账号权限以及相关接口是否满足你的环境。

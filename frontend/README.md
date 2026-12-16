# UIGPT 前端

Vue 3 单页应用，使用 Pinia、Vue Router 和 Vite 8。工作台包括对话、图片、视频、全屋设计、作品、知识库及账号管理。

在本目录使用 Node.js 22.12+ 的 22.x 执行以下命令。

```bash
npm ci
npm run dev
```

开发入口为 http://localhost:5173 。Vite 将同源 `/api` 代理到 `http://localhost:8088`。生产构建运行 `npm run build`，原 Dockerfile 会把 `dist/` 放入 Nginx 镜像。

页面和路由分别在 `src/views/`、`src/router/`。共享导航在 `src/layouts/`，交互组件在 `src/components/`，服务端请求在 `src/api/`。生产环境的 SPA 回退和 SSE 转发配置见 `nginx/default.conf.template`。

完整的功能、数据库初始化及运行命令见[项目 README](../README.md) 和[Miren 本地部署手册](../docs/miren.md)。

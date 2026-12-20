# kataxuqi — Kata 容器 GitHub 工作流续期脚本

本仓库是 `hc990275/kataxuqi`，定位为 **KataBump（卡塔）容器账号的 GitHub Actions 自动续期脚本仓库**。核心脚本 `kata_renew.py` 通过 SeleniumBase UC 模式穿透 Cloudflare Turnstile / ALTCHA，登录 KataBump 控制台按实际到期日智能决策：有效期充裕时只校正日期并打卡，临近到期时点击 Renew 并确认续期。

## 目录结构

| 文件 | 作用 |
| :--- | :--- |
| `kata_renew.py` | 主脚本：账号解析、可选代理池、过盾登录、到期读取、续期与通知 |
| `requirements.txt` | Python 依赖（seleniumbase、requests、pyyaml、urllib3） |
| `.github/workflows/kata-renew.yml` | GitHub Actions 工作流：每日定时 + 手动触发，运行续期并回写 `renew_dates.json` |

## 工作流程

1. `schedule` 每天 UTC 01:00（北京时间 09:00）触发，也支持 `workflow_dispatch` 手动触发。
2. 安装系统依赖（xvfb 等）与 Python 依赖，用 `xvfb-run` 提供虚拟显示。
3. 从 GitHub Repository Secrets 读取账号与可选配置，运行 `kata_renew.py`。
4. 脚本按账号输出结果；`renew_dates.json` 有变化时由工作流自动提交回仓库。
5. 截图作为 artifact 上传（保留 7 天），便于登录/过盾失败时排查。

## 凭据配置（全部放 GitHub Repository Secrets，不进仓库）

| Secret | 用途 | 是否必需 |
| :--- | :--- | :--- |
| `USERS_JSON` | KataBump 账号列表，JSON 数组，字段 `username`、`password`，可选 `serverId` | 必需 |
| `SUB_URL` / `PROXY_URL` / `S5_URL` / `HTTP_PROXY` | 可选代理源，脚本自动解析订阅 / S5 / TG / HTTP；不配置则直连 | 可选 |
| `TG_BOT_TOKEN` / `TG_CHAT_ID` / `TG_THREAD_ID` | 可选 Telegram 图文通知（支持话题） | 可选 |

账号示例（字段占位，非真实值）：

```json
[{"username":"<账号邮箱>","password":"<密码>","serverId":""}]
```

本地可用 `nacl` 对仓库 public key 加密后通过 GitHub API 写入 Secret；明文只留在受限私有凭据库，不写入本仓库、日志或聊天。

## 本地运行

```sh
pip install -r requirements.txt
# USERS_JSON 由受限环境注入，不要写入 .env 并提交
USERS_JSON='<受限文件读入>' xvfb-run -a python kata_renew.py
```

脚本在无 `serverId` 时会自动点击后台的 `See` 链接进入服务器详情；指定 `serverId` 时直接访问 `servers/edit?id=<id>`。通知与代理均为可选项，未配置时静默跳过或直连。

## 维护约定

- 账号密码只在私有凭据库保存，本仓库仅引用 Secret 名，不含真实凭据。
- 续期结果以脚本输出、`renew_dates.json` 与截图为准；登录失败、CF 盾超时不算续期成功。
- 新增账号时更新 `USERS_JSON` Secret；新增账号凭据先入私有库并登记键名，再同步 Secret。

# 松雨调香学堂·训练香样盒配样

松雨调香学堂每期为三间教室编配可反复领用的嗅辨训练样盒。教务用盲评量表排除几乎重复的香样、记录遗漏香型并签发瓶位清单。

## 业务流程

1. 08:30 评香老师从 aroma_panel_nov.csv 导入四组课件香样的六维盲评均分。
2. 08:45 教务核对柑橘、花香、木香、松柏四组参考瓶（松柏仅 14 瓶，柑橘、花香各 200 余瓶），0–10 分量表沿用本期题卡。
3. 09:10 用本期课堂样瓶评估二维香型地图，按瓶号哈希稳定分层留出独立参考瓶计算应力与覆盖门槛。
4. 09:20 将 4 个瓶位交给最贴近本香型参考的受支持候选瓶，并保留被替代瓶的编码。
5. 09:30 将 SR-NEW-01 松柏偏样与 SR-W-OD 木香偏离样交还双人盲评，偏样不入盒。
6. 10:00 教具管理员复核并原子导出瓶位与覆盖缺口，按清单为三间教室贴签；导出中断保留完整旧版。

覆盖判定在每个香型**自身参考的标准化空间**内进行：候选瓶只与同香型参考比较，距离与门槛
只取决于香液本身，其他香型参考瓶增加或减少都不会改变本香型的结论。二维地图另用各香型
等权尺度与最多 192 个均衡地标做经典 MDS（双中心化 + 样本外投影），按整瓶留出样本报告相对
距离应力，覆盖门槛取留出样本最近邻距离的 95% 分位。训练/留出划分按瓶号哈希固定分层，
补进参考瓶不改变旧瓶归属，重跑瓶位逐字节一致。配样先按香型各取最贴近参考的代表瓶并按
香型定序，空余瓶位再按偏离就近、瓶号递补；超出参考范围的偏样一律退回盲评。单数据集最多
8000 瓶，满载计算在 512 MiB 内存、12 秒内完成（实测约 0.3 秒、60 MiB）。

导出走临时文件 + `os.replace` 原子替换：写入中断只会留下临时文件，已签发的旧版清单保持
完整可读；同一 run 重复导出复用内容寻址的同一文件。容器内清单落盘于 `EXPORT_DIR`
（默认 `/var/lib/yangfan/exports`，通过 `export-data` 卷持久化）。

## 启动

```sh
cp .env.example .env
docker compose up -d --build --wait
curl -fsS http://127.0.0.1:19543/healthz
```

示例配置启用模拟数据，适用于 localhost。API 文档位于
`http://127.0.0.1:19543/docs`。Python 必须为 **3.11.2**。
五个服务使用同一套 Compose，FastAPI 和计算 worker 共用 Python 镜像，
NGINX 提供本机 HTTP 入口，PostgreSQL 保存数据版本、计算和签审，Redis 提供 worker 唤醒与登录限流。

| 角色 | 演示账号 | 操作 |
|---|---|---|
| analyst | analyst@demo.local | 上传 CSV，提交异步计算 |
| reviewer | reviewer@demo.local | 查看审计，复核签发或退回 |
| viewer | viewer@demo.local | 查看数据、结果及签发清单 |

密码均为 `Yangfan-demo-2026`。通过 `POST /api/auth/login` 取得 JWT，
其余业务请求设置 `Authorization: Bearer <token>`。
`docker compose exec -T backend python -m scripts.seed_demo` 可重复初始化演示账号和快照。
独立部署时更新 `JWT_SECRET`、`DB_PASSWORD`，并将 `SEED_DEMO` 设为 `false`。

## 接口

| 流程 | 请求 |
|---|---|
| 读取字段与业务说明 | `GET /api/profile` |
| 读取样本版本和记录 | `GET /api/datasets`、`GET /api/datasets/{dataset_id}/rows` |
| 导入版本 | `POST /api/datasets`，请求体 UTF-8 CSV，头 `Content-Type: text/csv` 与 `X-Dataset-Name` |
| 提交计算 | `POST /api/runs`，JSON 为 `{"dataset_id":"…","options":{}}` |
| 轮询实算和查阅交接清单 | `GET /api/runs/{run_id}`、`GET /api/plans/{run_id}` |
| 记录复核 | `POST /api/plans/{run_id}/review`，JSON 为 `{"decision":"approved","note":"已核对明细"}`，退回用 `returned` |
| 导出已签发的工作清单 | `GET /api/plans/{run_id}/export` |

数据导入按内容哈希去重。CSV 须包含下列字段和唯一的 `case_id`。
`cohort` 接受 `history`（参考或训练）和 `candidate`（待计算）。

| 字段 | 类型 |
|---|---|
| `accord` | category |
| `fresh` | number |
| `green` | number |
| `floral` | number |
| `woody` | number |
| `spice` | number |
| `sweet` | number |

## 模型参数

- `kit_slots` 训练样盒最多瓶位数，整数 1–12，默认 4
- 单数据集上限 8000 行、请求体 8 MiB（网关 `client_max_body_size` 同为 8m）

计算状态为 `queued`、`running`、`succeeded`、`failed`。
计算失败通过 run 的 `error` 返回，修正输入后可提交新 run。
种子由 `backend/src/business/demo.py` 生成，模型拟合与业务分流位于 `backend/src/business/`。

验收测试与满载基准（无需数据库，需配置四个连接变量以通过 `settings` 导入）：

```sh
python3.11 -I backend/tests/test_pine_class.py   # 偏离判定、稳定性、配样、导出、满载约束
python3.11 -I backend/scripts/benchmark_load.py  # 8000 瓶耗时与内存基准
```
底层 API、存储和签审在 `backend/src/`，镜像启动与演示数据初始化位于 `backend/`。
本地开发可在 `backend/` 下安装 `requirements.txt`，设置 Compose 中的四个连接及认证变量并运行
`uvicorn src.main:app` 和 `python -m src.worker`。

停止栈用 `docker compose down`。项目采用 [MIT](LICENSE)。

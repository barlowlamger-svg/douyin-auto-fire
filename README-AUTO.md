# 抖音自动续火花 — 自动检测版

在原来云端版（固定 9 人名单）基础上加了自动检测：每天 00:01 先扫一遍你的抖音聊天列表，自动找出新出现的火花好友，再一起发。

## 它怎么工作

每天 00:01（Asia/Shanghai）GitHub Actions 运行一次：

1. 用 `DOUYIN_COOKIE` 登录抖音网页版，打开私信列表。
2. 滚动加载全部会话，逐个读火花徽标（`app/spark_scan.py`）。
3. 符合以下任一条件就发 `🔥`：
   - 火花天数 ≥ 10 天（`min_days`，默认 10）
   - 火花断了 / 待重燃 / 重燃中（`重燃中 1/3`、`待重燃`等）
4. 群聊不发（名字以 `群` 结尾，或 `名字(人数)` 这种群）。
5. 每天最多发 30 人（`max_targets`，防风控）。

## 最重要的兜底：固定名单永远在

`auto_detect.always_include` 里是你已经确认的 9 个人：

爱丽丝梦游、小李、嚼星人、悲伤荷包蛋、L朱猪、大橘、大饼果子+油条、我的眼中世界真的很美很模糊、𝔂𝓵𝓭.觅遇🐑

这 9 个人**不管扫描有没有读到他们的火花，都会发**。扫描失败也不会中断整轮，只会回落到固定名单继续发。

所以最坏的情况是“今天没发现新人”，永远不会是“把老人丢了”。

## 新增文件（相对原版）

- `app/spark_scan.py` — 扫描 + 解析 + 筛选，含详细注释
- `tests/test_spark_scan.py` — 8 个单元测试（本地已跑过，8/8 通过）
- `DOUYIN_CONFIG-AUTO.json` — 带 `auto_detect` 的新配置模板
- `.github/workflows/send.yml` — 定时已改成 `1 0 * * *` Asia/Shanghai，并多上传一份 `spark-scan.json`

## 改动的文件

- `app/models.py` — 加 `AutoDetectConfig`
- `app/config.py` — 解析 `auto_detect`
- `app/main.py` — 登录成功后先扫描、合并名单，再发；扫描报告写到 `artifacts/spark-scan.json`

## 部署：替换 fork 里的 4 个文件 + 更新一个 Secret

仓库：`https://github.com/barlowlamger-svg/douyin-auto-fire`

1. 把这 4 个文件传到仓库里覆盖原文件：
   - `app/spark_scan.py`（新增）
   - `app/models.py`
   - `app/config.py`
   - `app/main.py`
   - 顺带把 `.github/workflows/send.yml` 也覆盖（定时 + 上传扫描报告）
2. 去 Settings → Secrets → `DOUYIN_CONFIG`，把内容换成 `DOUYIN_CONFIG-AUTO.json` 的全文。
   `DOUYIN_COOKIE` 不用动。
3. Actions → Send Douyin Messages → Run workflow，`dry_run` 选 true，跑一次。
   - 看日志里的 `自动检测：扫描 X 个会话，待发送 Y 人` 那一行
   - 去 Artifacts 下载 `douyin-spark-scan-<run_id>`，打开 `spark-scan.json`，看 `to_send` 和 `skipped`，确认新人有没有被正确挑出来、有没有误伤群聊
4. Dry Run 没问题后，什么都不用再动，第二天 00:01 就会按自动检测跑了。

## 怎么看它每天发现了谁

每次运行都会在 Artifacts 里留一份 `spark-scan.json`（保留 7 天），里面有：

- `to_send`：今晚发给谁、为什么发（`15天 ≥ 10天` / `重燃中 1/3` / `固定名单`）
- `skipped`：扫到了但没发的（天数不够、没读到火花、群聊）
- `all_rows`：每个会话的原始文字，方便排查为什么某个人没被挑出来

## 诚实提醒：这个版本哪里可能不准

- 抖音一改网页版面，火花徽标的位置/类名就可能变。代码里用了多重信号（`NN天`、`重燃中 1/3`、纯数字徽标 + 火焰标记），也把原始文字全写进 `spark-scan.json` 方便排查，但不能保证 100% 认准。
- 火花徽标如果是纯图片、没有任何文字，解析器认不出来，那个人就只会靠 `always_include` 兜底，或者等你手动告诉我名字加进去。
- `𝔂𝓵𝓭.觅遇🐑` 那个灰色水滴、数字 30 的情况就是例子：它在固定名单里，所以一定会发；但自动检测不一定能从图标判断它，单独靠扫描可能漏。
- 群聊判断靠名字：以 `群` 结尾或带 `(人数)` 的跳过。如果有个单聊好友名字刚好以 `群` 结尾，会被误跳过——告诉我，我加到 `always_include` 里就能绕过。

## 配置说明（`DOUYIN_CONFIG` 里的 `auto_detect`）

```json
"auto_detect": {
  "enabled": true,
  "min_days": 10,
  "include_broken": true,
  "include_reigniting": true,
  "max_targets": 30,
  "always_include": ["爱丽丝梦游", "小李", "..."],
  "exclude": []
}
```

- `enabled: false` 就回到老版本行为，只发固定名单。
- `exclude` 里写名字，可以让某个人即使火花够了也不发。
- `min_days` 改成 1，就是“只要有火花就发”，不建议，人数一多容易风控。

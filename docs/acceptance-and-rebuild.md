# ABB COMLI 1.0.0 验收、重建与清理

本页是可移交的测试包说明，只覆盖本版本已交付内容，不代表整版结项或
平台/真机验收通过。

## 制品核对

- 资源中心条目版本 1.0.0，镜像固定为
  `ghcr.io/thingspanel/thingspanel-connector-abb-comli@sha256:9f5ff8c648d989d4fb02b46c5d8fc6f76feea7997814bad04f4dcddf2671beaa`，架构 linux/amd64 与 linux/arm64。
- 安装前按 README 的 `cmd/check-image` 步骤核对本机镜像记录；子清单
  摘要不足以通过检查，也不能据此断言镜像损坏。
- 仓库当前无版本 tag/Release 可核对时，以资源中心固定摘要与签名安装
  目录为准，不要用浮动标签代替。

## 脱敏配置与样本

- `examples/config.example.json` 为脱敏示例，地址/令牌/EUI 均为占位，
  部署时替换为隔离环境的值，禁止把真实凭据提交进仓库。
- `examples/inspect-amd64.json`、`examples/inspect-arm64.json` 为正常
  inspect 样本；`examples/inspect-invalid-null.json` 为必须拒绝的反例。
- 依赖由 `go.mod`/`go.sum` 锁定，构建使用 `-mod=readonly`。

## 干净重建与冒烟

在干净检出目录运行：

```bash
bash examples/smoke.sh
```

脚本只在自建临时目录构建，依次做 `go vet ./...`、
`go test -count=1 ./...`（含协议正常/异常用例与样本测试）、构建
check-image 并跑正常/反例样本；结束时仅删除该临时目录。

协议范围：COMLI 只读寄存器：正常用例为本地 TCP 夹具返回合法 type 0 应答并读回寄存器值；异常用例覆盖校验和错误、位序反转与帧字段不符（见 driver_test.go 的 TestWire/TestVectors）。

## 平台验收（需隔离 ThingsPanel）

有隔离平台时再做：从签名目录安装本版本、检查 `/health`、创建物模型
与设备、绑定数据源/订阅、发送已知样本并读回遥测。无平台时以上为
未验项，不得用本地模拟结果替代。

## 定向清理

仅清理本次 test/temporary 资源：脚本临时目录、本地构建产物与测试
进程；保留源码、文档与验收证据。不删除共享卷、正式资源或未知对象。

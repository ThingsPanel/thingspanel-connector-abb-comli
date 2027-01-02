# ABB COMLI 断连与全组失败回归（脱敏）

适用版本：1.0.0。全部示例使用合成数据与本机回环地址，不含真实设备、账号或凭据。

## 行为约定

- 网关断连（连接后立即关闭、回复中途断开、连接被拒绝）时，采集返回错误且不返回任何数据。
- 多点位全组采集：任一点位失败，整组失败；已读到的前序点位不会作为部分成功上报。
- 上下文取消（超时）时采集及时返回错误，不长时间阻塞。
- 发现（Discover）依赖一次成功采集，网关不可达时同样失败，不产生虚拟设备。

## 运行回归

```bash
go test -run 'TestD7|TestWire|TestVectors' -count=1 -v .
go vet ./...
go test -count=1 ./...
```

测试在 `regression_d7_test.go`：本地 TCP 模拟网关覆盖无回复断连、首点成功后中途断帧、网关关闭、回复停滞时取消四种场景，断言均为错误且无部分数据。

## 重建示例（离线）

```bash
# 固定源码提交后构建双架构二进制（示例，版本以发布记录为准）
GOOS=linux GOARCH=amd64 go build -o /tmp/abb-comli-amd64 .
GOOS=linux GOARCH=arm64 go build -o /tmp/abb-comli-arm64 .
```

镜像部署前用 `cmd/check-image` 校验平台与固定摘要，方法见 README。真实网关、串口帧与平台绑定读回不在本文档验证范围内，需在隔离平台环境另行验收。

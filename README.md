# ABB COMLI binary register candidate

## 安装前检查

在 [ThingsPanel 资源中心](https://r.thingspanel.cn/marketplace/plugins/device/abb-comli) 核对 **ABB COMLI 1.0.0**。下方检查工具仅适用于该版本的指定镜像。资源中心的镜像索引列出 Linux AMD64 和 ARM64。仓库里的 `device-connector.yaml` 使用 ARM64 示例标签，安装时应以目标环境的签名目录和资源中心固定摘要为准。

本插件只读。先在隔离的设备网络中配置串口转 TCP 网关，确认站号、寄存器范围和网关是否已反转位序。安装后按下方示例添加数据源，替换示例地址，绑定设备并对照已知寄存器值。若没有快照，检查每个测点的读数，任意一个读取失败都会阻止本次整组上报。

如需提前核对本机镜像，可在有 Docker 和 Go 1.22 或更高版本的 Linux 主机取得含检查工具（`cmd/check-image`）的源码。固定使用提交 `b29042431cbee973bdb3897e5928d59106f33b22`，不要用浮动的分支或标签代替：

```bash
git clone https://github.com/ThingsPanel/thingspanel-connector-abb-comli.git
cd thingspanel-connector-abb-comli
git checkout b29042431cbee973bdb3897e5928d59106f33b22
```

按目标平台设置 `platform`，ARM64 主机改为 `linux/arm64`。拉取步骤需要访问镜像仓库，检查程序只读取标准输入，不启动容器；输入超过 4 MiB 会被拒绝。脚本须开启 Bash `pipefail`，避免管道前段失败被后段掩盖。Docker API 1.49 或更高版本应显式用 `docker image inspect --platform` 指定平台：

```bash
set -o pipefail
platform=linux/amd64
image='ghcr.io/thingspanel/thingspanel-connector-abb-comli@sha256:9f5ff8c648d989d4fb02b46c5d8fc6f76feea7997814bad04f4dcddf2671beaa'
go build -o ./check-image ./cmd/check-image
docker pull --platform "$platform" "$image"
docker image inspect --platform "$platform" "$image" | ./check-image "$platform"
echo '本机镜像记录与目标平台和索引摘要匹配'
```

旧版 Docker 若不支持 `inspect --platform`，只可在与目标相同架构的主机上、且 inspect 输出的 `Os`/`Architecture` 明确与目标一致时去掉该参数使用；跨架构记录或平台信息不明确时不要据此判断。

退出码 0 表示本机记录匹配。非零时暂停安装，核对平台、版本及 `RepoDigests` 中的完整仓库名和索引摘要。如果 Docker 只记录了某个平台的子清单摘要，工具也会拒绝；子清单摘要不足以通过检查，但这本身不能断言镜像损坏，此时应核实索引与子清单的对应关系。不要把镜像 ID 或子清单摘要当作索引摘要。检查结果不证明镜像来源、签名、实机连通性或安装成功。

通过当前环境的 ThingsPanel 插件安装入口选择该版本。若安装目录没有该版本，请联系维护者核对签名目录。安装后从服务所在内网检查 `/health`，再按上面的步骤验证设备数据。不要公开 SDK 管理端口。

## Protocol and configuration

Read-only master request type 2 and transfer reply type 0 over an already configured raw serial-to-TCP gateway. Supports standard register numbers 0..3071 (address 0x4000+16*register), one signed or unsigned 16-bit register per request; validates STX/ETX, destination master 00, stamp, frame address, quantity and XOR checksum. For COMLI's unusual binary-bit order, configurable per-byte reversal is provided; the gateway or serial adapter must preserve physical bit order, and you must confirm whether gateway already reverses binary bytes. No writes, extended registers, IO events, scans, serial configuration, alarm acknowledgments or other operations. No transport authentication; use an approved isolated network.

```json
{"source_id":"comli-line","host":"192.0.2.10","port":2000,"station":1,"binary_bit_order":"msb_transparent","points":[{"name":"counter","type":"UINT16","register":1}]}
```
A collection starts with stamp 0 then alternates 1/2. Receiver's collection time is observed_at. One bindable device per source. All reads must succeed before publishing a snapshot. SDK v1.1.0 lifecycle; no downlink.
Sources: [ABB AC800M communications, COMLI §5](https://library.e.abb.com/public/6a203d3016146ec6c12578570041d62a/3BSE035982-510_-_en_AC_800M_5.1_Communication_Protocols.pdf), [Sulzer COMLI register manual 81300048 §§1.1–1.2](https://www.sulzer.com/-/media/files/products/pumps-accessories/pump-controllers/product-information/manuals/pcx_register_manual_81300048.ashx?la=en), [COMLI protocol implementation examples](https://orumjensen.dk/produkter/ps4/comliprot.htm). Run go test ./... and go build -buildvcs=false . Local fixture only, not ABB hardware certification.

验收、干净重建与清理见 [docs/acceptance-and-rebuild.md](docs/acceptance-and-rebuild.md)，脱敏配置与 inspect 样本见 `examples/`。

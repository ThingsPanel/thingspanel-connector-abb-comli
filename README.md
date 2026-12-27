# ABB COMLI binary register candidate

Read-only master request type 2 and transfer reply type 0 over an already configured raw serial-to-TCP gateway. Supports standard register numbers 0..3071 (address 0x4000+16*register), one signed or unsigned 16-bit register per request; validates STX/ETX, destination master 00, stamp, frame address, quantity and XOR checksum. For COMLI's unusual binary-bit order, configurable per-byte reversal is provided; the gateway or serial adapter must preserve physical bit order, and you must confirm whether gateway already reverses binary bytes. No writes, extended registers, IO events, scans, serial configuration, alarm acknowledgments or other operations. No transport authentication; use an approved isolated network.

```json
{"source_id":"comli-line","host":"192.0.2.10","port":2000,"station":1,"binary_bit_order":"msb_transparent","points":[{"name":"counter","type":"UINT16","register":1}]}
```
A collection starts with stamp 0 then alternates 1/2. Receiver's collection time is observed_at. One bindable device per source. All reads must succeed before publishing a snapshot. SDK v1.1.0 lifecycle; no downlink.
Sources: [ABB AC800M communications, COMLI §5](https://library.e.abb.com/public/6a203d3016146ec6c12578570041d62a/3BSE035982-510_-_en_AC_800M_5.1_Communication_Protocols.pdf), [Sulzer COMLI register manual 81300048 §§1.1–1.2](https://www.sulzer.com/-/media/files/products/pumps-accessories/pump-controllers/product-information/manuals/pcx_register_manual_81300048.ashx?la=en), [COMLI protocol implementation examples](https://orumjensen.dk/produkter/ps4/comliprot.htm). Run go test ./... and go build -buildvcs=false . Local fixture only, not ABB hardware certification.

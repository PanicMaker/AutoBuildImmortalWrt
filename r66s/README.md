# R66S 升级维护

针对 lunzn,fastrhino-r66s、ImmortalWrt 25.12 系列、512 字节扇区的 MBR 磁盘。只手动运行 Actions，构建产物在 Actions 的 Artifacts。系统分区固定为 2048 MiB，内核分区 16 MiB。编译不读取私有配置，也不执行刷机。编译器和固件源的可用性以实际构建为准。

## 备份

使用电脑上的 Python 3.11+ 和 OpenSSH，先确认 SSH 主机指纹已受信任。进入 r66s 目录，使用仓库外、仅本人可读的目录。默认目标 root@192.168.100.1，可用 --host 更改。备份含明文密钥和登录状态，须加密离线保存。/data、overlay 写入层、/etc、Docker 独立程序与默认系统备份均保留。运行中的容器或嵌套数据挂载会阻止备份。先安排维护时段并确保应用已停止写入。在线文件备份不具备整盘镜像或数据库事务一致性。

    python r66.py backup ../../snapshot
    python r66.py validate ../../snapshot
    python r66.py verify

## 固件检查

将下载的产物解压到同一目录，使用实际镜像和 manifest 文件名。先独立核实产物来源，再运行下列命令。检查脚本会从电脑通过 SSH 上传到临时目录，仅执行 sysupgrade -T，退出时清理。任何失败均应停止。校验和只检测损坏。

    python check.py IMAGE MANIFEST ../../snapshot root@192.168.100.1

要求镜像只有 p1、p2，起始扇区分别为 65536、131072，长度分别为 32768、4194304。磁盘 p3 从 4325376 开始。检查 SquashFS、内核分区余量、插件清单和备份完整性。升级前另存当前固件和救援介质，最好离线克隆 eMMC。不要强制刷写、重分区或将整盘镜像直接写入 eMMC。

## 维护窗口

全程使用有线 LAN 和本地 SSH。准备独立网络和备用设备。禁止依赖正在升级的 DNS、代理和远程隧道。经人工复核后，实际升级须使用 sysupgrade 的 -f 参数指定 compact.tgz，避免使用 LuCI 默认大备份。脚本没有刷机命令。精简包包含登录、网络、挂载、Tailscale 状态、自定义 nftables 和 Docker 启动保护，缺少独立 Docker 程序时会拒绝启动旧引擎。首次开机到恢复完成前，代理、DNS、主题及相关服务可能不可用。

    python r66.py restore ../../snapshot
    python r66.py rollback ../../snapshot

以上仅预检。restore 恢复 extras.tgz，包括原生 Docker、OpenClash、Maofan、Lucky、NatFrp、LAN Wake。部分插件按文件恢复，apk 不会自动登记这些文件。升级后复核依赖和插件版本。rollback 用 restore.tgz 覆盖备份范围内的配置及扩展文件，不删除新增文件，不回退固件。需要回退系统时先通过救援介质恢复兼容的原版本。两种模式均不覆盖 /data。若 p3 丢失，停止写入并从离线副本救援。若证书更新，先比较有效期与配对密钥，再从 data.tgz 按需提取。

实际写入前先确认本地 SSH 可用、/data UUID 一致，停止 dockerd、openclash、mosdns、tailscale、lucky、natfrp、maofan-collector 等相关服务。给对应命令追加 --apply --safety ../../before-change，提供全新的安全备份目录。写入非原子，出错时保留 SSH 连接并检查 before.tar。完成后手动核对服务启用状态、fw4 check 和挂载，再决定是否重启。运行 verify，另从 LAN 验证登录、分流、容器及 DNS，从外网验证 WAN 隔离和 Tailscale 子网访问。

# Beaver 桌面账户

原生 Windows 版在左下角提供 NAccount 入口，参考 Loom 的系统浏览器 + PKCE 回调流程。不登录也可以继续使用本地项目，账户不会接管项目所有权、AI 配置或 Loom 的登录态。

## 注册与配置

- 在 NAccount 为 Beaver 注册独立的公共桌面客户端，允许授权码、PKCE S256、无客户端密钥，scope 为 openid profile。不要复用 Loom 的公开客户端 ID，也不要配置客户端密钥到安装包。
- 精确回调为 http://127.0.0.1:8766/v1/naccount/callback；发行者固定为 https://auth.aiaimimi.com。仅登录期间监听本机回环。已登记 Beaver Desktop 公共客户端，正常构建使用其公开 ID。独立环境可通过 BEAVER_NACCOUNT_CLIENT_ID 在构建时或当前 Beaver 进程的环境中覆盖公共客户端 ID。Beaver 不发送 nonce，因为 NAccount 3.5.1 不承诺在 ID Token 回传该值；仍强制校验 PKCE、一次性 state、RS256 签名、issuer、audience、时效及 UserInfo 主体。
- 已验证的显示名和到期时间等身份摘要用 Windows DPAPI 加密保存。授权码、令牌、PKCE verifier 不进入 WebView、本机业务 API、项目文件或持久化存储。暂不申请离线权限，过期后需要重新授权。退出只清除 Beaver 的本机登录记录，不注销浏览器的单点登录，也不影响 Loom。

## 验收

1. 在隔离的 Windows 用户数据目录打开 Beaver，验证左下角在展开和收起时均能打开账户窗口。覆盖为无效客户端 ID 时，应显示配置或登录错误，而不是假登录。
2. 使用已登记的 Beaver 客户端，登录应打开系统浏览器；授权后返回 Beaver，侧栏显示账号名。取消、回调端口占用、授权拒绝都要能重试。
3. 重开仍能读取未过期的本机身份摘要。退出后重新打开应显示未登录；本地项目列表不变。服务端真实账号验收与本地模拟测试是两件事。

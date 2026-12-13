# PurePyBlog v1.0.0

本版包含 QQ 邮箱注册、会员审核与会话管理、首页和归档编辑、组件样式、背景媒体、音乐播放器及由站主管理的 AI 助手。

## 本地运行

解压后进入含 start.py 的目录，运行 python3 start.py --host 127.0.0.1 --port 8080。基础功能使用 Python 标准库和 SQLite，matplotlib 为可选依赖。访问 http://127.0.0.1:8080/admin ，新站首次使用默认密码 admin123，立即在概览修改密码后再开放访问。会员入口为 /login。

## 服务器部署

1. 把程序放入 /opt/purepy_blog，确认 /usr/bin/python3 可用。升级已有站点前停服并备份 data/ 和原代码，保留已有 data/。首次启动会创建表。回滚时停服并恢复成套备份。
2. 将 deploy/purepyblog.service 放入 /etc/systemd/system/。建议添加专用 User 和 Group，赋予其 data/ 读写权限。执行 systemctl daemon-reload 和 systemctl enable --now purepyblog，升级后执行 systemctl restart purepyblog。
3. 修改 deploy/purepyblog.conf 中的 blog.example.com。模板使用 Nginx 的 http_sub_module 和独立虚拟主机，根路径跳转到 /PurePyBlog/。与现有站点合并时检查根路径规则。部署到 /etc/nginx/conf.d/ 后运行 nginx -t，再执行 systemctl reload nginx。示例使用 HTTP，正式使用前配置 HTTPS。
4. 站主通过 ssh -N -L 18080:127.0.0.1:8080 用户名@服务器 建立本机隧道，从 http://127.0.0.1:18080/admin 登录。会员管理中填写 QQ SMTP 授权码并测试邮件。AI 设置中选择服务商、模型、Key 和额度。内置闪传预设指向第三方 HTTP 地址，使用前请检查 blog/ai.py 中的服务地址与传输方式。
5. data/ 存放文章、会员、会话、上传文件和服务密钥，请单独加密备份。公开包不含生产数据。新安装使用空库，需自行配置外观和服务。

"""通用加解密基础设施。

放在 common 层是因为它被凭证、实例、访问审计等多个 app 共用：
业务 app 可以依赖 common，common 不能反向依赖业务 app。
"""

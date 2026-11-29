"""Sticky Session proxy pool enforcing strict 1-account : 1-static-IP binding."""

from __future__ import annotations

from matrix.models import AccountSpec, ProxySpec


class ProxyBindingError(RuntimeError):
    """Raised when proxy binding violates anti-risk isolation rules."""


class StickyProxyPool:
    """Binds each account_id to a single immutable sticky proxy session (no random rotation)."""

    def __init__(self, proxies: list[ProxySpec] | None = None) -> None:
        self._proxies: dict[str, ProxySpec] = {
            p.proxy_id: p for p in (proxies or [])
        }
        self._account_bindings: dict[str, str] = {}
        self._reverse_bindings: dict[str, str] = {}

    def register_proxy(self, proxy: ProxySpec) -> None:
        self._proxies[proxy.proxy_id] = proxy

    def bind_account(self, account: AccountSpec) -> ProxySpec | None:
        """Bind an account to its configured sticky proxy, rejecting shared or mismatched bindings."""
        if not account.proxy_id:
            return None

        proxy = self._proxies.get(account.proxy_id)
        if proxy is None:
            raise ProxyBindingError(
                f"Account '{account.account_id}' references unknown proxy_id '{account.proxy_id}'."
            )

        if proxy.region != account.region:
            raise ProxyBindingError(
                f"Region mismatch: account '{account.account_id}' is '{account.region.value}' "
                f"but proxy '{proxy.proxy_id}' is '{proxy.region.value}'."
            )

        existing_proxy = self._account_bindings.get(account.account_id)
        if existing_proxy is not None and existing_proxy != proxy.proxy_id:
            raise ProxyBindingError(
                f"Immutable sticky binding violation for '{account.account_id}': "
                f"already bound to '{existing_proxy}', cannot rotate to '{proxy.proxy_id}'."
            )

        existing_owner = self._reverse_bindings.get(proxy.proxy_id)
        if existing_owner is not None and existing_owner != account.account_id:
            raise ProxyBindingError(
                f"Proxy '{proxy.proxy_id}' is already bound to '{existing_owner}'; "
                f"cannot share with '{account.account_id}'."
            )

        self._account_bindings[account.account_id] = proxy.proxy_id
        self._reverse_bindings[proxy.proxy_id] = account.account_id
        return proxy

    def get_proxy(self, account_id: str) -> ProxySpec | None:
        proxy_id = self._account_bindings.get(account_id)
        if proxy_id is None:
            return None
        return self._proxies.get(proxy_id)

    def get_proxy_url(self, account_id: str) -> str | None:
        proxy = self.get_proxy(account_id)
        return proxy.to_url() if proxy is not None else None

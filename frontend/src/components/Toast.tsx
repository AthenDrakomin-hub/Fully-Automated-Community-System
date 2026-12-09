import { Toaster as SonnerToaster } from "sonner";

/**
 * 全局 Toast：Sonner 自带队列、位置堆叠、关闭按钮、键盘可达。
 * 主题跟随 <html class="dark">，无需手动传参。
 * 页面通过 `reportError()` / `toast()` 直接调用，不再有 mock 总线。
 */
export default function ToastHost() {
  return (
    <SonnerToaster
      position="top-right"
      richColors
      closeButton
      visibleToasts={4}
      toastOptions={{
        classNames: {
          toast: "border border-border bg-card text-foreground shadow-lg",
          description: "text-muted-foreground",
          actionButton: "bg-primary text-primary-foreground",
          cancelButton: "bg-muted text-muted-foreground",
        },
      }}
    />
  );
}

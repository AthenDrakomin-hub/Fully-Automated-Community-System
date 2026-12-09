import { Spinner as Icon } from "./ui/spinner";

interface Props {
  message?: string;
  size?: "sm" | "md";
}

/** 区块级加载占位（页面主体用）。 */
export default function Spinner({ message, size = "md" }: Props) {
  return (
    <div className="flex flex-col items-center gap-3 py-10 text-muted-foreground">
      <Icon className={size === "sm" ? "h-4 w-4" : "h-6 w-6"} />
      {message && <p className="text-sm">{message}</p>}
    </div>
  );
}

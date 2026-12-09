import { Switch } from "./ui/switch";

interface Props {
  checked: boolean;
  onChange: (v: boolean) => void;
  disabled?: boolean;
  label?: string;
}

/** 开关。底层 Radix Switch：键盘可达、aria-checked 正确。 */
export default function Toggle({ checked, onChange, disabled, label }: Props) {
  return (
    <Switch
      checked={checked}
      onCheckedChange={onChange}
      disabled={disabled}
      aria-label={label}
    />
  );
}

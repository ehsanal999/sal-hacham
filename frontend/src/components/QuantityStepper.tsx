import { MAX_PACKAGES } from "../state/basket";

interface Props {
  value: number;
  onChange: (n: number) => void;
  label: string;
}

export function QuantityStepper({ value, onChange, label }: Props) {
  return (
    <div className="stepper" role="group" aria-label={label}>
      <button type="button" onClick={() => onChange(value + 1)} disabled={value >= MAX_PACKAGES} aria-label="הוספת יחידה">
        +
      </button>
      <output aria-live="polite">{value}</output>
      <button type="button" onClick={() => onChange(value - 1)} disabled={value <= 1} aria-label="הפחתת יחידה">
        −
      </button>
    </div>
  );
}

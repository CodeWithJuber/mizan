import { useLocation, useNavigate } from "react-router-dom";
import { Select, SelectContent, SelectGroup, SelectItem, SelectLabel, SelectTrigger, SelectValue } from "@/components/ui/select";
import type { Group } from "./SettingsLayout";

/** On a phone: one picker in place of a row of links that scrolls sideways. */
export default function SettingsPagePicker({ groups }: { groups: Group[] }) {
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const items = groups.flatMap((group) => group.items);
  const current = items.find(
    (item) => pathname === item.to || pathname.startsWith(`${item.to}/`),
  );
  return (
    <Select
      items={items.map((item) => ({ value: item.to, label: item.label }))}
      value={current?.to ?? null}
      onValueChange={(next) => {
        if (next) navigate(String(next));
      }}
    >
      <SelectTrigger aria-label="Settings page" className="h-9 w-full">
        <SelectValue placeholder="Choose a page" />
      </SelectTrigger>
      <SelectContent alignItemWithTrigger={false}>
        {groups.map((group) => (
          <SelectGroup key={group.label}>
            <SelectLabel>{group.label}</SelectLabel>
            {group.items.map((item) => (
              <SelectItem key={item.to} value={item.to}>
                {item.label}
              </SelectItem>
            ))}
          </SelectGroup>
        ))}
      </SelectContent>
    </Select>
  );
}

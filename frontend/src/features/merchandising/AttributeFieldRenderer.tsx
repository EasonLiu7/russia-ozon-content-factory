import { Form, Input, Select } from "antd";

type ContractField = {
  id: string;
  name?: string;
  is_required?: boolean;
  is_collection?: boolean;
  dictionary?: Array<{ value: string; label?: string }>;
};

export function AttributeFieldRenderer({ field }: { field: ContractField }) {
  const label = `${field.name || field.id}${field.is_required ? "（必填）" : ""}`;
  return (
    <Form.Item name={["attributes", field.id]} label={label} rules={field.is_required ? [{ required: true, message: `请填写${field.name || field.id}` }] : []}>
      {field.dictionary?.length ? (
        <Select mode={field.is_collection ? "multiple" : undefined} showSearch options={field.dictionary.map((item) => ({ value: item.value, label: item.label ?? item.value }))} />
      ) : (
        <Input placeholder={`填写 ${field.name || field.id}`} />
      )}
    </Form.Item>
  );
}

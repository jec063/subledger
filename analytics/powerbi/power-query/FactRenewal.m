let
    Separator = if Text.Contains(SourceFolder, "\") then "\" else "/",
    Raw = if UseCsv then
        Table.PromoteHeaders(Csv.Document(File.Contents(SourceFolder & Separator & "csv" & Separator & "FactRenewal.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]), [PromoteAllScalars=true])
        else Excel.Workbook(File.Contents(SourceFolder & Separator & "SubLedger_Finance_Data.xlsx"), null, true){[Item="FactRenewal",Kind="Table"]}[Data],
    Selected = Table.SelectColumns(Raw, {"OrganizationKey", "SnapshotDate", "Currency", "SubscriptionKey", "VendorKey", "DepartmentKey", "DueDate", "Charge"}, MissingField.Error),
    Cleaned = Table.TransformColumns(Selected, List.Transform(Table.ColumnNames(Selected), (col) => {col, (v) => if v is text then (if Text.Trim(v) = "" then null else Text.Trim(v)) else v})),
    Typed = Table.TransformColumnTypes(Cleaned, {{"OrganizationKey", type text}, {"SnapshotDate", type date}, {"Currency", type text}, {"SubscriptionKey", type text}, {"VendorKey", type text}, {"DepartmentKey", type text}, {"DueDate", type date}, {"Charge", Currency.Type}}, "en-AU"),
    Invalid = Table.SelectRows(Typed, each [OrganizationKey] = null or [SnapshotDate] = null or [Currency] = null or [SubscriptionKey] = null or [VendorKey] = null or [DepartmentKey] = null or [DueDate] = null or [Charge] = null or [OrganizationKey] = "" or [Currency] = "" or [SubscriptionKey] = "" or [VendorKey] = "" or [DepartmentKey] = "" or [Charge] < 0 or not List.Contains({"AUD","USD","NZD","EUR","GBP","CAD","JPY","SGD"},[Currency])),
    Checked = if Table.IsEmpty(Invalid) then Typed else error "Invalid or missing FactRenewal field",
    UniqueKeys = if Table.RowCount(Checked) = Table.RowCount(Table.Distinct(Checked, {"SubscriptionKey", "DueDate"})) then Checked else error "Duplicate FactRenewal key"
in
    UniqueKeys

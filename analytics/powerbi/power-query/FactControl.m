let
    Separator = if Text.Contains(SourceFolder, "\") then "\" else "/",
    Raw = if UseCsv then
        Table.PromoteHeaders(Csv.Document(File.Contents(SourceFolder & Separator & "csv" & Separator & "FactControl.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]), [PromoteAllScalars=true])
        else Excel.Workbook(File.Contents(SourceFolder & Separator & "SubLedger_Finance_Data.xlsx"), null, true){[Item="FactControl",Kind="Table"]}[Data],
    Selected = Table.SelectColumns(Raw, {"OrganizationKey", "Organization", "SnapshotDate", "Currency", "Metric", "Scope", "SourceValue", "ModelValue", "Difference", "Tolerance", "Status", "Explanation"}, MissingField.Error),
    Cleaned = Table.TransformColumns(Selected, List.Transform(Table.ColumnNames(Selected), (col) => {col, (v) => if v is text then (if Text.Trim(v) = "" then null else Text.Trim(v)) else v})),
    Typed = Table.TransformColumnTypes(Cleaned, {{"OrganizationKey", type text}, {"Organization", type text}, {"SnapshotDate", type date}, {"Currency", type text}, {"Metric", type text}, {"Scope", type text}, {"SourceValue", Currency.Type}, {"ModelValue", Currency.Type}, {"Difference", Currency.Type}, {"Tolerance", Currency.Type}, {"Status", type text}, {"Explanation", type text}}, "en-AU"),
    Invalid = Table.SelectRows(Typed, each [OrganizationKey] = null or [Organization] = null or [SnapshotDate] = null or [Currency] = null or [Metric] = null or [Scope] = null or [SourceValue] = null or [ModelValue] = null or [Difference] = null or [Tolerance] = null or [Status] = null or [Explanation] = null or [OrganizationKey] = "" or [Organization] = "" or [Currency] = "" or [Metric] = "" or [Scope] = "" or [Status] = "" or [Explanation] = "" or [SourceValue] < 0 or [ModelValue] < 0 or [Tolerance] < 0 or not List.Contains({"AUD","USD","NZD","EUR","GBP","CAD","JPY","SGD"},[Currency])),
    Checked = if Table.IsEmpty(Invalid) then Typed else error "Invalid or missing FactControl field",
    UniqueKeys = if Table.RowCount(Checked) = Table.RowCount(Table.Distinct(Checked, {"Currency", "Metric", "Scope"})) then Checked else error "Duplicate FactControl key"
in
    UniqueKeys

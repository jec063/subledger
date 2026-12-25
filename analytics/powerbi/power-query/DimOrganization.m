let
    Separator = if Text.Contains(SourceFolder, "\") then "\" else "/",
    Raw = if UseCsv then
        Table.PromoteHeaders(Csv.Document(File.Contents(SourceFolder & Separator & "csv" & Separator & "DimOrganization.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]), [PromoteAllScalars=true])
        else Excel.Workbook(File.Contents(SourceFolder & Separator & "SubLedger_Finance_Data.xlsx"), null, true){[Item="DimOrganization",Kind="Table"]}[Data],
    Selected = Table.SelectColumns(Raw, {"OrganizationKey", "Organization", "EmployeeCount"}, MissingField.Error),
    Cleaned = Table.TransformColumns(Selected, List.Transform(Table.ColumnNames(Selected), (col) => {col, (v) => if v is text then (if Text.Trim(v) = "" then null else Text.Trim(v)) else v})),
    Typed = Table.TransformColumnTypes(Cleaned, {{"OrganizationKey", type text}, {"Organization", type text}, {"EmployeeCount", Int64.Type}}, "en-AU"),
    Invalid = Table.SelectRows(Typed, each [OrganizationKey] = null or [Organization] = null or [EmployeeCount] = null or [OrganizationKey] = "" or [Organization] = "" or [EmployeeCount] < 0),
    Checked = if Table.IsEmpty(Invalid) then Typed else error "Invalid or missing DimOrganization field",
    UniqueKeys = if Table.RowCount(Checked) = Table.RowCount(Table.Distinct(Checked, {"OrganizationKey"})) then Checked else error "Duplicate DimOrganization key"
in
    UniqueKeys

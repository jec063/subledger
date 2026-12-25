let
    Separator = if Text.Contains(SourceFolder, "\") then "\" else "/",
    Raw = if UseCsv then
        Table.PromoteHeaders(Csv.Document(File.Contents(SourceFolder & Separator & "csv" & Separator & "DimCurrency.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]), [PromoteAllScalars=true])
        else Excel.Workbook(File.Contents(SourceFolder & Separator & "SubLedger_Finance_Data.xlsx"), null, true){[Item="DimCurrency",Kind="Table"]}[Data],
    Selected = Table.SelectColumns(Raw, {"Currency", "Decimals"}, MissingField.Error),
    Cleaned = Table.TransformColumns(Selected, List.Transform(Table.ColumnNames(Selected), (col) => {col, (v) => if v is text then (if Text.Trim(v) = "" then null else Text.Trim(v)) else v})),
    Typed = Table.TransformColumnTypes(Cleaned, {{"Currency", type text}, {"Decimals", Int64.Type}}, "en-AU"),
    Invalid = Table.SelectRows(Typed, each [Currency] = null or [Decimals] = null or [Currency] = "" or [Decimals] < 0 or not List.Contains({"AUD","USD","NZD","EUR","GBP","CAD","JPY","SGD"},[Currency])),
    Checked = if Table.IsEmpty(Invalid) then Typed else error "Invalid or missing DimCurrency field",
    UniqueKeys = if Table.RowCount(Checked) = Table.RowCount(Table.Distinct(Checked, {"Currency"})) then Checked else error "Duplicate DimCurrency key"
in
    UniqueKeys

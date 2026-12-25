let
    Separator = if Text.Contains(SourceFolder, "\") then "\" else "/",
    Raw = if UseCsv then
        Table.PromoteHeaders(Csv.Document(File.Contents(SourceFolder & Separator & "csv" & Separator & "DimSubscription.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]), [PromoteAllScalars=true])
        else Excel.Workbook(File.Contents(SourceFolder & Separator & "SubLedger_Finance_Data.xlsx"), null, true){[Item="DimSubscription",Kind="Table"]}[Data],
    Selected = Table.SelectColumns(Raw, {"SubscriptionKey", "Contract", "PlanKey", "Plan", "Frequency", "Pricing", "StartDate", "EndDate", "CancelDate"}, MissingField.Error),
    Cleaned = Table.TransformColumns(Selected, List.Transform(Table.ColumnNames(Selected), (col) => {col, (v) => if v is text then (if Text.Trim(v) = "" then null else Text.Trim(v)) else v})),
    Typed = Table.TransformColumnTypes(Cleaned, {{"SubscriptionKey", type text}, {"Contract", type text}, {"PlanKey", type text}, {"Plan", type text}, {"Frequency", type text}, {"Pricing", type text}, {"StartDate", type date}, {"EndDate", type date}, {"CancelDate", type date}}, "en-AU"),
    Invalid = Table.SelectRows(Typed, each [SubscriptionKey] = null or [Contract] = null or [PlanKey] = null or [Plan] = null or [Frequency] = null or [Pricing] = null or [StartDate] = null or [SubscriptionKey] = "" or [Contract] = "" or [PlanKey] = "" or [Plan] = "" or [Frequency] = "" or [Pricing] = ""),
    Checked = if Table.IsEmpty(Invalid) then Typed else error "Invalid or missing DimSubscription field",
    UniqueKeys = if Table.RowCount(Checked) = Table.RowCount(Table.Distinct(Checked, {"SubscriptionKey"})) then Checked else error "Duplicate DimSubscription key"
in
    UniqueKeys

# openCost Reporting

CODA provides exporting your publication and contract data in the **openCost** format (XML). You can access it from the **Reporting** page in the navigation menu, via the *openCost Reports* card. 

```{admonition} Note
CODA also provides exporting funding request data with their associated costs to CSV format. See [CSV Export](csv-export.md) for further explanation. 
```

The openCost export feature allows you to generate standardized XML reports of your institution's publication costs and publishing contracts. openCost is a community-developed standard for exchanging publication cost data, making it easier to share transparent cost information with funding organizations, libraries, and other institutions.

### What is openCost?

openCost is an XML-based format designed specifically for reporting publication costs in scholarly publishing. It provides a standardized way to represent:

- Publication metadata (titles, DOIs, publication types, journals)
- Associated costs and invoices
- Publishing contracts and transformative agreements
- Cost sharing arrangements between institutions
- Publisher and funding information

By using openCost, your institution can easily exchange cost data with other organizations, funding bodies, or contribute to transparency initiatives in scholarly publishing.

### Overview

The openCost overview page displays all previously generated openCost reports. Each item in the list shows:

- Report title and generation date
- Reporting period (start and end dates)
- Number of publications included
- Number of contracts included
- Validation status (red exclamation mark; if there are any warnings or issues)

From this page, you can download existing reports as XML files, view detailed information, create new reports, or delete old ones.

![](/_static/img/export_list_view.png)

### Generating a New Report

To create a new openCost report:

1. Click the **New** button on the overview page for openCost reports
2. Enter a descriptive **title** for your report (e.g., "2025 Q1 Publication Costs")
3. Select the **reporting period** by choosing start and end dates (refers to paid invoice dates)
4. Apply filters if needed (see below)
5. Click **Generate Report**

CODA will automatically gather all publications and contracts from your institution that fall within the specified date range and create an openCost XML report. Included are publications and contracts that are listed on paid invoices within the period of time you specified. 

![](/_static/img/export_generate_new.png)

#### Filtering Options

You can use filters to control which publications are included in the openCost report. The following filters are available:

- **Review Result**: Filter by review status (Open, Approved, Rejected, Costs Waived, Closed)
- **Labels**: Include or exclude specific labels
- **Payment Method**: Direct, Reimbursement, or Unknown
- **Open Access Type**: Gold, Diamond, Hybrid, etc.
- **Publication State**: Published, Submitted, Accepted, Rejected, Unknown
- **Publication Type**: Article or Monograph
- **Funding Source**: Filter by specific funding source

### Understanding Validation Messages

After generating a report, CODA will validate the data against the openCost schema requirements. You may see:

- **Success message**: Your report was generated without any issues
- **Warning message**: The report was created but contains some validation warnings (e.g., missing optional fields that would improve the data quality)
- **Error message**: The report is missing information that is needed to generate a valid openCost report

The following conditions are reported:

| Condition | Level | Effect on the XML |
|---|---|---|
| Contract has no ESAC ID or opencostid | Warning | Contract is exported with ESAC `UNKNOWN` |
| Publication has no DOI | Warning | Exported with title and journal instead |
| DOI-less publication has no publisher | Warning | Exported with `Unknown Publisher` |
| Contract has no participation start or end date | Error | Contract is excluded |
| No institution name or identifier | Error | Publication or contract is excluded |
| Publication has no exportable invoice and no linked contract | Error | Publication is excluded |
| Contract has no exportable invoice | Error | Contract is excluded |
| Invoice has no invoice date | Error | Invoice is excluded |
| Invoice has no positions with a cost type or currency openCost accepts | Error | Invoice is excluded |
| Some positions have an unsupported cost type or currency | Error | Invoice is kept; those positions are excluded |

Validation errors and warnings don't prevent you from downloading and using the report, but they indicate fields that could be completed to provide more comprehensive data. You can view detailed validation information on the report detail page, where links are provided to fix the issues.

![](/_static/img/export_messages.png)

```{admonition} Note
After fixing an issue on a publication, contract, or invoice that is already in the report, use the **Regenerate** button on the report's detail page to have the changes included. Regeneration does not add new report items; see [Regenerating a Report](#regenerating-a-report).
```

### Regenerating a Report

The **Regenerate** button on a report's detail page refreshes that report from your current CODA data. It re-reads the publications, contracts, and invoices that already belong to the report, recomputes its XML file and validation issues, and then takes you back to the detail page with an up-to-date count of errors and warnings.

Regeneration does **not** re-run the original filters. The report's membership is fixed when it is generated:

- A publication, contract, or invoice added to CODA afterwards does not join the report, even if it matches the original filters.
- Adding a contract to an invoice or publication that is already in the report does not add that contract to the report.
- A new invoice for a publication that is already in the report does not join.
- New positions on an invoice that is already in the report **do** flow through, provided the publication or contract they belong to is already in the report.

Regeneration also re-reads values that have no validation rule of their own. Correcting these values takes effect without a warning naming the change, though the change can still fix or trigger one of the rules above:

- invoice numbers, creditors, amounts, and positions
- publication titles, link and identifier values, publication type, and cost sharing
- institution hierarchy and the home institution configured in preferences

Warnings and errors are recomputed on every regeneration, so fixing a missing DOI, publisher, ESAC ID or opencostid, participation period, or institution removes the corresponding issue, and removing required data adds one.

To include new publications, contracts, or invoices, use **Reuse Filters For New Report** on the detail page to create a new report with the same filters. A report item leaves the report only if its CODA record is deleted.

This keeps the report's identity — its title, ID and reporting period stay the same — so fixing incomplete data and regenerating is preferable to creating a duplicate report. The download filename reflects the new generation date.

### Report Details

Clicking on a report from the overview page will show you detailed information including:

- Complete publication list with titles, DOIs, and cost information
- Contract information with associated publications
- Individual invoices and their positions
- Links back to the original CODA records (funding requests, contracts, invoices)

This detail view allows you to review the data before downloading the XML file and provides convenient navigation back to the source records if you need to make corrections.

![](/_static/img/export_detail_view.png)

```{admonition} Note
Each openCost report holds the XML document as it was at its last generation. If you update a publication, contract, or invoice that is already in the report, the stored report does not change by itself — use the **Regenerate** button above to refresh it, or keep the old report as a historical record. Adding new publications, contracts, or invoices does not change the report; create a new report with **Reuse Filters For New Report** instead.
```

### Downloading the XML File

To download an openCost XML report:

1. Navigate to the Export overview page or open a specific report's detail page
2. Click the **Download XML** button
3. The XML file will be saved to your device with a filename that includes the report title, ID, and generation date

The downloaded XML file can be:
- Shared with funding organizations or library consortia
- Imported into cost analysis tools
- Submitted to transparency initiatives
- Used for internal reporting and analysis

### Deleting Reports

If you no longer need a report, you can delete it:

1. Locate the report on the overview page or open its detail page
2. Click the **Delete Report** button
3. Confirm the deletion when prompted

```{admonition} Warning
Deleting a report is permanent and cannot be undone. Make sure you've saved any XML files you need before deleting a report.
```

### Cost Sharing and Multi-Institutional Publications

CODA's openCost export fully supports publications with cost sharing arrangements between multiple institutions. When a publication has costs split between several organizations, this information is automatically included in the openCost XML with the `external_costsplitting` field set appropriately. This information is set in the [funding requests](fundingrequests.md). 

### Contract and Invoice Grouping

For publications linked to transformative agreements or other publishing contracts, CODA automatically includes:

- Contract identifiers (ESAC Registry IDs and opencostids)
- Contract period information
- Invoice groupings that link publications to their contracts
- Individual invoice positions with detailed cost breakdowns

This comprehensive data structure helps track how publications relate to institutional agreements and enables better analysis of contract performance.

### What's Next?

We're continuously working to expand CODA's exporting capabilities. Future releases intend to include:

- Additional export formats (JSON)
- Monitoring dashboards to visualize data
- Custom report filters (by publisher, contract, funding source, etc.)



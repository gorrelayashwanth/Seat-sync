import { Link } from "react-router-dom";
import UploadPanel from "../components/UploadPanel";
import { Card, PageTitle } from "../components/ui";

export default function Upload() {
  return (
    <>
      <PageTitle title="Upload data" subtitle="Add student registrations from a CSV or Excel file, for when the portal is not connected." />
      <Card className="mb-5">
        <ol className="list-decimal space-y-1 pl-6 text-lg text-slate-700">
          <li>Press <strong>Download template</strong> to get the Excel file with the right columns.</li>
          <li>Fill it in (or use a ready file from the <code>sample_data</code> folder, e.g. <code>registrations_150.csv</code>).</li>
          <li>Choose the file and press <strong>Preview</strong>. SeatSync checks every row and shows which rows have mistakes.</li>
          <li>Press <strong>Import</strong>. Good rows are added; rows with mistakes are skipped and listed.</li>
          <li>Then set up <Link className="text-brand underline" to="/rooms">Rooms</Link> and go to <Link className="text-brand underline" to="/plan">Seating plan</Link> to generate the plan.</li>
        </ol>
      </Card>
      <UploadPanel />
    </>
  );
}

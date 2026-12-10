import { fireEvent, render, screen } from "@testing-library/react";
import { DecisionBadge, ErrorChip, EvidenceChip, RouteBadge } from "./ui";

describe("badges", () => {
  it("labels decisions and routes in French", () => {
    render(
      <>
        <DecisionBadge decision="covered" />
        <DecisionBadge decision={null} />
        <RouteBadge route="fraud_review" />
      </>,
    );
    expect(screen.getByText("Couvert")).toBeInTheDocument();
    expect(screen.getByText("Rejeté")).toBeInTheDocument();
    expect(screen.getByText("Revue fraude")).toBeInTheDocument();
  });

  it("explains an error state in its tooltip", () => {
    render(<ErrorChip state="extraction_failed" />);
    expect(screen.getByText("extraction_failed")).toHaveAttribute("title", expect.stringContaining("aucun paiement automatique"));
  });

  it("reports the hovered evidence", () => {
    const onHover = vi.fn();
    render(<EvidenceChip id="ev-pdf-estimate-amount" onHover={onHover} />);
    fireEvent.mouseEnter(screen.getByRole("button"));
    expect(onHover).toHaveBeenCalledWith("ev-pdf-estimate-amount");
    fireEvent.mouseLeave(screen.getByRole("button"));
    expect(onHover).toHaveBeenLastCalledWith(null);
  });
});

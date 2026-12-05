export function ManagerScreen() {
  return (
    <main className="shop desk">
      <header className="topbar">
        <span className="mark">Desk</span>
        <nav className="top-links">
          <a href="/">Shop</a>
          <a href="/erp">Books</a>
        </nav>
      </header>
      <p className="phase">Warehouse</p>
      <p className="reply">Vendor reviews, payments, and delivery live here.</p>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>Action</th>
              <th>Where it will write</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>4 digit PIN</td>
              <td>Vaibhav still connects the lock</td>
            </tr>
            <tr>
              <td>Approve a vendor over budget</td>
              <td>fact_manager_review</td>
            </tr>
            <tr>
              <td>Record a payment</td>
              <td>fact_payment, then cash and receivable</td>
            </tr>
            <tr>
              <td>Mark delivered</td>
              <td>Closes the order. The books page keeps the history</td>
            </tr>
          </tbody>
        </table>
      </div>
    </main>
  );
}

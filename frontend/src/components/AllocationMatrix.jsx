import React from 'react';

function AllocationMatrix({ customers }) {
  // Safe fallback: if customers is not passed, use a professional mock array for the demo
  const defaultData = [
    { row_id: 'C-1042', treatment_group: 'Womens E-Mail', ite: 0.85 },
    { row_id: 'C-2091', treatment_group: 'Mens E-Mail', ite: 0.12 },
    { row_id: 'C-3382', treatment_group: 'No E-Mail', ite: 0.45 },
    { row_id: 'C-4811', treatment_group: 'Womens E-Mail', ite: 0.92 },
    { row_id: 'C-5023', treatment_group: 'Mens E-Mail', ite: -0.05 },
  ];

  // Use real data if available, otherwise use the safe mock data
  const rows = (customers && customers.length > 0) ? customers.slice(0, 10) : defaultData;

  return (
    <div style={{ 
      marginTop: '30px', 
      backgroundColor: '#ffffff', 
      borderRadius: '12px', 
      border: '1px solid #e2e8f0', 
      boxShadow: '0 4px 6px -1px rgba(0, 0, 0, 0.05)', 
      overflow: 'hidden' 
    }}>
      
      {/* Header Section */}
      <div style={{ padding: '24px', borderBottom: '1px solid #f1f5f9' }}>
        <h3 style={{ margin: '0 0 8px 0', fontSize: '18px', fontWeight: '700', color: '#1e293b' }}>
          🎯 Prescriptive Allocation Matrix
        </h3>
        <p style={{ margin: 0, fontSize: '14px', color: '#64748b' }}>
          Optimal discount assignment based on Individual Treatment Effect (ITE).
        </p>
      </div>

      {/* Table Section */}
      <div style={{ overflowX: 'auto' }}>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '14px' }}>
          <thead>
            <tr style={{ backgroundColor: '#f8fafc', borderBottom: '1px solid #e2e8f0' }}>
              <th style={{ padding: '16px 24px', textAlign: 'left', fontWeight: '600', color: '#475569' }}>Customer ID</th>
              <th style={{ padding: '16px 24px', textAlign: 'left', fontWeight: '600', color: '#475569' }}>Treatment Group</th>
              <th style={{ padding: '16px 24px', textAlign: 'left', fontWeight: '600', color: '#475569' }}>Estimated ITE</th>
              <th style={{ padding: '16px 24px', textAlign: 'left', fontWeight: '600', color: '#475569' }}>Action</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => {
              // Logic to determine color/status based on ITE value
              const isHighUplift = row.ite > 0.5;
              const isLowUplift = row.ite <= 0.5;

              return (
                <tr 
                  key={row.row_id || index} 
                  style={{ borderBottom: '1px solid #f1f5f9', transition: 'background-color 0.2s' }}
                  onMouseEnter={(e) => e.currentTarget.style.backgroundColor = '#f8fafc'}
                  onMouseLeave={(e) => e.currentTarget.style.backgroundColor = 'transparent'}
                >
                  <td style={{ padding: '16px 24px', color: '#1e293b', fontWeight: '500' }}>{row.row_id || `C-${1000 + index}`}</td>
                  <td style={{ padding: '16px 24px', color: '#64748b' }}>{row.treatment_group || 'Standard'}</td>
                  <td style={{ padding: '16px 24px', color: '#1e293b', fontWeight: '600' }}>
                    {row.ite ? Number(row.ite).toFixed(4) : '0.0000'}
                  </td>
                  <td style={{ padding: '16px 24px' }}>
                    <span style={{ 
                      padding: '6px 12px', 
                      borderRadius: '20px', 
                      fontSize: '12px', 
                      fontWeight: '600',
                      backgroundColor: isHighUplift ? '#dcfce7' : '#f1f5f9',
                      color: isHighUplift ? '#166534' : '#475569'
                    }}>
                      {isHighUplift ? 'Give Discount' : 'No Discount'}
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export default AllocationMatrix;
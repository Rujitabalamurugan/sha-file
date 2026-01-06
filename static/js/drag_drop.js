document.addEventListener('DOMContentLoaded', function() {
    const dropZone = document.getElementById('drop-zone');
    const fileInput = document.getElementById('file-input');
    const resultsTableBody = document.getElementById('batch-results-body');
    const batchForm = document.getElementById('batch-form');

    if (!dropZone || !batchForm) return; // Only run on the batch_upload page

    // 1. Drag-and-Drop Handlers
    ['dragenter', 'dragover', 'dragleave', 'drop'].forEach(eventName => {
        dropZone.addEventListener(eventName, preventDefaults, false);
    });

    function preventDefaults(e) {
        e.preventDefault();
        e.stopPropagation();
    }

    // Highlight drop zone when item is dragged over it
    ['dragenter', 'dragover'].forEach(eventName => {
        dropZone.addEventListener(eventName, () => dropZone.classList.add('drag-over'), false);
    });

    ['dragleave', 'drop'].forEach(eventName => {
        dropZone.addEventListener(eventName, () => dropZone.classList.remove('drag-over'), false);
    });

    dropZone.addEventListener('drop', handleDrop, false);

    function handleDrop(e) {
        const dt = e.dataTransfer;
        const files = dt.files;
        handleFiles(files);
    }
    
    // Allow clicking the drop zone to open the file input
    dropZone.addEventListener('click', () => {
        fileInput.click();
    });

    // Handle files selected via input field
    fileInput.addEventListener('change', (e) => {
        handleFiles(e.target.files);
    });

    // 2. File Processing and AJAX Submission
    function handleFiles(files) {
        const formData = new FormData();
        const fileListArray = Array.from(files);
        
        if (fileListArray.length === 0) return;
        
        resultsTableBody.innerHTML = ''; // Clear previous results
        document.getElementById('batch-results-table').style.display = 'block';

        fileListArray.forEach((file, index) => {
            formData.append('files[]', file);
            
            // Add initial "Pending" row to the table
            resultsTableBody.innerHTML += `
                <tr id="row-${index}">
                    <td>${file.name}</td>
                    <td colspan="4"><span class="text-info">Processing...</span></td>
                </tr>
            `;
        });
        
        // Disable form elements during processing
        document.getElementById('batch-submit-btn').disabled = true;

        // Send files to the backend
        fetch(batchForm.action, {
            method: 'POST',
            body: formData
        })
        .then(response => {
            if (!response.ok) {
                // If the server returns a non-200 status (like 413 from MAX_CONTENT_LENGTH)
                throw new Error(`HTTP error! status: ${response.status}`);
            }
            return response.json();
        })
        .then(data => {
            updateResultsTable(data);
        })
        .catch(error => {
            console.error('Error during batch processing:', error);
            // Display an error message to the user
            resultsTableBody.innerHTML = `<tr><td colspan="5" class="text-danger">Error: Could not process files. Check file size limits (16MB).</td></tr>`;
        })
        .finally(() => {
            document.getElementById('batch-submit-btn').disabled = false;
        });
    }
    
    // 3. Update Results Table with data from backend (UPDATED)
    function updateResultsTable(results) {
        resultsTableBody.innerHTML = ''; // Clear "Processing" rows
        
        const resultsDataInput = document.getElementById('results-data');
        resultsDataInput.value = JSON.stringify(results);

        results.forEach(r => {
            let verifiedClass = 'text-muted';
            if (r.verified === 'MATCH') verifiedClass = 'match-status';
            else if (r.verified === 'MISMATCH') verifiedClass = 'mismatch-status';
            
            // Construct the download URL using Flask's routing pattern
            // Note: We encode the filename to handle spaces and special characters
            const downloadUrl = `/download-checksum/${encodeURIComponent(r.filename)}/${r.computed_hash}`;

            resultsTableBody.innerHTML += `
                <tr>
                    <td>${r.filename}</td>
                    <td>${r.computed_hash}</td>
                    <td>${r.expected_hash || 'N/A'}</td>
                    <td class="${verifiedClass}">${r.verified}</td>
                    <td>
                        <a href="${downloadUrl}" class="btn btn-sm btn-outline-info" 
                           download="${r.filename}.sha1" title="Download Checksum File">
                            ⬇️ Checksum
                        </a>
                    </td>
                </tr>
            `;
        });
    }
});

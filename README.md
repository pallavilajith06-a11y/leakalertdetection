# LeakAlert – Local Backend Using SQLite and Flask

LeakAlert uses Python, Flask and SQLite to manage pipeline details, repair bookings, engineer inspections and supervisor approvals. It runs locally for free without paid APIs or cloud services.

**Requirements:** Python 3.10+, VS Code and an internet connection for map loading.

**Setup:** Open the project in VS Code and run these commands:
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```
Open **http://127.0.0.1:5000** in your browser.

**Main Features:**
1. **Pipeline Monitoring:** Displays pressure, flow readings and leakage status.
2. **Location Mapping:** Shows sample pipeline routes using green, orange and red colours.
3. **Guest Booking:** Allows users to book repair assistance.
4. **Engineer Portal:** Engineers can view bookings and submit repair reports.
5. **Supervisor Verification:** Supervisors can approve or reject repair requests.
6. **SMS Notification:** Creates a sample SMS record after approval.
7. **Customer Feedback:** Guests can rate the repair service and add comments.
8. **SQLite Database:** Stores bookings, inspections, approvals and feedback.

**Sample Locations:** Kengeri, Whitefield, Indiranagar, Koramangala, Jayanagar, Electronic City and other areas of Bengaluru.

**Limitations:** Pipeline readings and routes are simulated, SMS messages are not actually sent, and the demo engineer portal does not have individual login security. The application is intended for local demonstration only.

**Conclusion:** LeakAlert combines pipeline monitoring, leakage detection, repair booking and verification in one application using free technologies.

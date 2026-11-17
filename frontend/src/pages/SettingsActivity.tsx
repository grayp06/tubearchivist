import { useEffect, useState } from 'react';
import SettingsNavigation from '../components/SettingsNavigation';
import Button from '../components/Button';
import loadActivityLog, {
  ActivityCategoryType,
  ActivityItemType,
  ActivityLogResponseType,
  ActivityStatusType,
  ActivityTriggerType,
} from '../api/loader/loadActivityLog';
import clearActivityLog from '../api/actions/clearActivityLog';

const ACTIVE_POLL_MS = 3000;
const IDLE_POLL_MS = 15000;

const STATUS_LABELS: Record<ActivityStatusType, string> = {
  busy: 'Busy',
  running: 'Running',
  success: 'Completed',
  failed: 'Failed',
  stopped: 'Stopped',
};

const formatTimestamp = (timestamp: number | null) => {
  if (!timestamp) return null;

  const date = new Date(timestamp * 1000);
  const isToday = date.toDateString() === new Date().toDateString();
  const label = isToday
    ? date.toLocaleTimeString()
    : date.toLocaleString(undefined, { dateStyle: 'short', timeStyle: 'short' });

  return <span title={date.toLocaleString()}>{label}</span>;
};

const formatDuration = (seconds: number) => {
  const total = Math.max(Math.round(seconds), 0);
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const secs = total % 60;

  if (hours) return `${hours}h ${minutes}m`;
  if (minutes) return `${minutes}m ${secs}s`;

  return `${secs}s`;
};

const getDuration = (item: ActivityItemType, now: number) => {
  if (!item.started) return null;

  const end = item.finished ?? now;
  return formatDuration(end - item.started);
};

const getTriggerLabel = (item: ActivityItemType) => {
  if (item.trigger === 'schedule') return 'Schedule';
  if (item.trigger === 'system') return 'Automatic';

  return item.username ? `User: ${item.username}` : 'User';
};

const isActive = (item: ActivityItemType) => item.status === 'busy' || item.status === 'running';

const SettingsActivity = () => {
  const [response, setResponse] = useState<ActivityLogResponseType>();
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState<ActivityStatusType | ''>('');
  const [category, setCategory] = useState<ActivityCategoryType | ''>('');
  const [trigger, setTrigger] = useState<ActivityTriggerType | ''>('');
  const [refresh, setRefresh] = useState(0);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [now, setNow] = useState(() => Date.now() / 1000);

  const entries = response?.data ?? [];
  const paginate = response?.paginate;
  const hasActive = entries.some(isActive);

  useEffect(() => {
    let cancelled = false;

    (async () => {
      try {
        const activityResponse = await loadActivityLog({ page, status, category, trigger });
        if (cancelled) return;

        setResponse(activityResponse.data);
        setLoadError(null);
      } catch (error) {
        if (cancelled) return;

        console.log(error);
        setLoadError('Failed to load the activity log.');
      }

      if (!cancelled) setNow(Date.now() / 1000);
    })();

    return () => {
      cancelled = true;
    };
  }, [page, status, category, trigger, refresh]);

  useEffect(() => {
    const timeout = setTimeout(
      () => setRefresh(value => value + 1),
      hasActive ? ACTIVE_POLL_MS : IDLE_POLL_MS,
    );

    return () => clearTimeout(timeout);
  }, [hasActive, refresh, response]);

  const handleClear = async () => {
    await clearActivityLog();
    setPage(1);
    setRefresh(value => value + 1);
  };

  return (
    <>
      <title>TA | Activity Log</title>
      <div className="boxed-content">
        <SettingsNavigation />

        <div className="title-bar">
          <h1>Activity Log</h1>
        </div>

        <div className="settings-group">
          <p>
            Background tasks, scheduled or started by a user, and actions like deletes. Tasks show
            as <i>Busy</i> while they are scheduled and waiting to start, the start and end times
            are recorded when the work actually starts and ends.
          </p>

          <div className="activity-controls">
            <select
              value={status}
              onChange={event => {
                setStatus(event.target.value as ActivityStatusType | '');
                setPage(1);
              }}
            >
              <option value="">All statuses</option>
              {Object.entries(STATUS_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>

            <select
              value={category}
              onChange={event => {
                setCategory(event.target.value as ActivityCategoryType | '');
                setPage(1);
              }}
            >
              <option value="">All types</option>
              <option value="task">Background tasks</option>
              <option value="action">User actions</option>
            </select>

            <select
              value={trigger}
              onChange={event => {
                setTrigger(event.target.value as ActivityTriggerType | '');
                setPage(1);
              }}
            >
              <option value="">Any trigger</option>
              <option value="user">User</option>
              <option value="schedule">Schedule</option>
              <option value="system">Automatic</option>
            </select>

            <Button label="Refresh" onClick={() => setRefresh(value => value + 1)} />
            <Button
              label="Clear finished"
              title="Remove all completed, failed and stopped entries"
              onClick={handleClear}
            />
          </div>

          {loadError && <p className="danger-zone">{loadError}</p>}

          {response && entries.length === 0 && <p>No activity recorded yet.</p>}

          {entries.length > 0 && (
            <div className="activity-table-wrapper">
              <table className="activity-table">
                <thead>
                  <tr>
                    <th>Status</th>
                    <th>Activity</th>
                    <th>Triggered by</th>
                    <th>Queued</th>
                    <th>Started</th>
                    <th>Ended</th>
                    <th>Duration</th>
                    <th>Result</th>
                  </tr>
                </thead>
                <tbody>
                  {entries.map(item => (
                    <tr key={item.id}>
                      <td>
                        <span className={`activity-status activity-status-${item.status}`}>
                          {STATUS_LABELS[item.status] ?? item.status}
                        </span>
                      </td>
                      <td>
                        <span className="activity-title">{item.title}</span>
                        {item.detail && (
                          <span className="activity-detail" title={item.detail}>
                            {item.detail}
                          </span>
                        )}
                      </td>
                      <td>{getTriggerLabel(item)}</td>
                      <td className="activity-nowrap">
                        {item.category === 'task' ? formatTimestamp(item.created) : '-'}
                      </td>
                      <td className="activity-nowrap">
                        {formatTimestamp(item.started) ?? (
                          <span className="activity-muted">Waiting to start</span>
                        )}
                      </td>
                      <td className="activity-nowrap">
                        {formatTimestamp(item.finished) ?? (
                          <span className="activity-muted">
                            {item.started ? 'In progress' : '-'}
                          </span>
                        )}
                      </td>
                      <td className="activity-nowrap">{getDuration(item, now) ?? '-'}</td>
                      <td className="activity-result">{item.result ?? ''}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {paginate && paginate.last_page > 1 && (
            <div className="activity-pagination">
              <Button label="Previous" disabled={page <= 1} onClick={() => setPage(page - 1)} />
              <span>
                Page {paginate.current_page} of {paginate.last_page} ({paginate.total_hits} entries)
              </span>
              <Button
                label="Next"
                disabled={page >= paginate.last_page}
                onClick={() => setPage(page + 1)}
              />
            </div>
          )}
        </div>
      </div>
    </>
  );
};

export default SettingsActivity;

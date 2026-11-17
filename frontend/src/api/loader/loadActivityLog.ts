import APIClient from '../../functions/APIClient';

export type ActivityStatusType = 'busy' | 'running' | 'success' | 'failed' | 'stopped';
export type ActivityCategoryType = 'task' | 'action';
export type ActivityTriggerType = 'user' | 'schedule' | 'system';

export type ActivityItemType = {
  id: number;
  task_id: string | null;
  name: string;
  title: string;
  category: ActivityCategoryType;
  trigger: ActivityTriggerType;
  username: string | null;
  status: ActivityStatusType;
  detail: string | null;
  result: string | null;
  created: number;
  started: number | null;
  finished: number | null;
};

export type ActivityLogResponseType = {
  data: ActivityItemType[];
  paginate: {
    current_page: number;
    page_size: number;
    total_hits: number;
    last_page: number;
  };
};

export type ActivityLogFilterType = {
  page?: number;
  status?: ActivityStatusType | '';
  category?: ActivityCategoryType | '';
  trigger?: ActivityTriggerType | '';
};

const loadActivityLog = async ({ page, status, category, trigger }: ActivityLogFilterType) => {
  const searchParams = new URLSearchParams();

  if (page && page > 1) searchParams.append('page', page.toString());
  if (status) searchParams.append('status', status);
  if (category) searchParams.append('category', category);
  if (trigger) searchParams.append('trigger', trigger);

  const query = searchParams.toString();
  return APIClient<ActivityLogResponseType>(`/api/task/activity/${query ? `?${query}` : ''}`);
};

export default loadActivityLog;

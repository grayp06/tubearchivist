import APIClient from '../../functions/APIClient';

const clearActivityLog = async () => {
  return APIClient('/api/task/activity/', {
    method: 'DELETE',
  });
};

export default clearActivityLog;

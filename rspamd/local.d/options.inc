# Общие опции
dns {
  timeout = 2s;
  retransmits = 5;
}

# Не сканировать служебные исходящие (bounce и т.п.)
check_local = false;
check_authed = true;

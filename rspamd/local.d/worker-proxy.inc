# Milter-воркер для Postfix (self-scan)
bind_socket = "*:11332";
milter = yes;
upstream "local" {
  default = true;
}
count = 2;

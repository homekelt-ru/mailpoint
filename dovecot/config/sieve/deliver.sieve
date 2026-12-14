require ["fileinto", "mailbox"];
if header :matches "X-Spam-Status" "Yes,*" {
  fileinto :create "Junk";
  stop;
}

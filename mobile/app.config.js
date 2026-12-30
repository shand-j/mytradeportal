const baseConfig = require("./app.json");

const isStaging = process.env.EXPO_PUBLIC_APP_ENV === "staging";

module.exports = {
  expo: {
    ...baseConfig.expo,
    name: isStaging ? "My Trade Portal Staging" : baseConfig.expo.name,
  },
};
